// POST /request — listener track requests. The HTTP call returns immediately
// with a request id; the slow work (LLM matching, the pick cascade, intro
// generation, enqueue) runs in the background. GET /request/:id reports the
// outcome so the UI can poll for it.
import express from 'express';
import { randomUUID } from 'node:crypto';
import * as subsonic from '../music/subsonic.js';
import * as dj from '../llm/dj.js';
import * as library from '../music/library.js';
import { getFullContext } from '../context.js';
import { krGeneroDelBloque, krMinutosHastaGenero } from '../music/picker.js';
import { readFileSync, writeFileSync, existsSync } from 'node:fs';
import { queue } from '../broadcast/queue.js';
import * as djAgent from '../broadcast/dj-agent.js';
import * as session from '../broadcast/session.js';
import * as listeners from '../broadcast/listeners.js';
import * as webhooks from '../broadcast/webhooks.js';
import {
  checkRateLimit, clientIp,
  REQUESTS_DISABLED, REQUEST_TEXT_MAX, REQUEST_NAME_MAX,
} from '../middleware/ratelimit.js';

export const router = express.Router();

const shuffle = (arr) => [...arr].sort(() => Math.random() - 0.5);

// KR_PARQUEO ----------------------------------------------------------------
// Pedido de OTRO genero: no se corta el bloque; se guarda y sale cuando entre
// el proximo bloque de su genero (el oyente recibe el aviso con el estimado).
const KR_PARQUEO_FILE = '/var/sub-wave/pedidos-parqueados.json';
const krParqueoLee = (): any[] => {
  try {
    if (existsSync(KR_PARQUEO_FILE)) return JSON.parse(readFileSync(KR_PARQUEO_FILE, 'utf8')) || [];
  } catch {}
  return [];
};
const krParqueoEscribe = (lista: any[]) => {
  try { writeFileSync(KR_PARQUEO_FILE, JSON.stringify(lista, null, 1)); } catch {}
};

let krLiberando = false;
setInterval(async () => {
  if (krLiberando) return;
  krLiberando = true;
  try {
    const lista = krParqueoLee();
    if (!lista.length) return;
    const ahora = Date.now();
    const generoActual = krGeneroDelBloque();
    const quedan: any[] = [];
    for (const e of lista) {
      if (e.expiraEn && ahora > e.expiraEn) continue;           // vencido: fuera
      if (e.genero !== generoActual) { quedan.push(e); continue; }
      try {
        const ctx = await getFullContext();
        const introScript = await dj.generateIntro({
          track: e.track,
          context: ctx,
          requestedBy: e.requester,
          requestText: `${e.texto} [NOTA: el oyente la pidio hace un rato y le PROMETISTE ponerla en el bloque de ${e.genero}; ya llego el bloque, cumple la promesa con sabor.]`,
          recap: queue.getDjRecap(),
          recentTracks: queue.getRecentTracks(),
          recentOpeners: queue.getRecentOpeners(),
        });
        await queue.push({
          track: e.track, requestedBy: e.requester,
          intent: 'request', introScript, introKind: 'dj-speak',
        });
        session.appendTurn({
          role: 'dj', kind: 'request',
          text: introScript || `Pedido parqueado al aire: "${e.track.title}".`,
          meta: { trackId: e.track.id, requester: e.requester },
        });
        queue.log('request', `parqueado liberado en bloque ${generoActual}: ${e.track.title}`);
      } catch (err: any) {
        queue.log('error', `liberando parqueado: ${err.message}`);
        quedan.push(e);                                          // reintenta luego
      }
    }
    krParqueoEscribe(quedan);
  } finally {
    krLiberando = false;
  }
}, 45_000);
// KR_PARQUEO end --------------------------------------------------------------

// ---------------------------------------------------------------------------
// In-memory request ledger. Each POST /request mints an entry; the background
// resolver mutates it; GET /request/:id reads it. Ephemeral by design — a
// controller restart drops in-flight requests, which is fine: the track is
// already queued or it isn't, and the listener can just ask again.
// ---------------------------------------------------------------------------
const requests = new Map();
const REQUEST_TTL_MS = 10 * 60 * 1000;

function pruneRequests() {
  const cutoff = Date.now() - REQUEST_TTL_MS;
  for (const [id, entry] of requests) {
    if (entry.createdAt < cutoff) requests.delete(id);
  }
}

// Resolve "latest album by Diljit" style requests: find the artist, sort their
// albums by year, pick a song from the right album. Returns a Subsonic song or null.
async function pickByArtistAndSort({ artistName, sort, scope: _scope, recentIds }: { artistName: string; sort: string | null; scope: string; recentIds: Set<string> }) {
  try {
    const artists = await subsonic.searchArtists(artistName, { artistCount: 5 });
    if (artists.length === 0) return null;
    const artist = await subsonic.getArtist(artists[0].id);
    let albums = artist?.album || [];
    if (albums.length === 0) return null;

    if (sort === 'latest') {
      albums = [...albums].sort((a, b) => (b.year || 0) - (a.year || 0));
    } else if (sort === 'oldest') {
      albums = [...albums].sort((a, b) => (a.year || 9999) - (b.year || 9999));
    } else if (!sort) {
      // No explicit sort (a bare "play <artist>") → shuffle so the pick
      // spreads across the whole catalogue instead of always hitting the
      // first album Subsonic returns.
      albums = shuffle(albums);
    }
    // sort=popular → leave order as Subsonic returned

    // Try the top-ranked album first; if its tracks are all recently played,
    // walk down the list before giving up.
    for (const album of albums.slice(0, 5)) {
      const songs = await subsonic.getAlbum(album.id);
      if (songs.length === 0) continue;
      const fresh = songs.filter(s => !recentIds.has(s.id));
      const pool = fresh.length > 0 ? fresh : songs;
      // scope=album → random track from the album; scope=song → same thing here
      return pool[Math.floor(Math.random() * pool.length)];
    }
  } catch (err) {
    queue.log('error', `pickByArtistAndSort failed: ${err.message}`);
  }
  return null;
}

// Resolve a listener's free-text genre ("hip hop", "punjabi") to a genre value
// that actually exists in the library. search3 is a title/artist/album text
// match and can't query the genre tag, so genre requests must go through
// getSongsByGenre with an exact genre name. Returns the matched name or null.
async function resolveGenre(name) {
  try {
    return await subsonic.resolveGenreName(name);
  } catch (err) {
    queue.log('error', `resolveGenre failed: ${err.message}`);
    return null;
  }
}

// ---------------------------------------------------------------------------
// Background resolver — everything the listener used to wait on. Mutates the
// ledger entry to `resolved` (track queued) or `failed` (no match / error).
// `ctx` from getFullContext() is fetched once here and threaded through every
// path, instead of the four separate fetches the inline handler used to do.
// ---------------------------------------------------------------------------
// KR_BLOCKLIST: la lista familiar (kultura_clean_filter.py) tambien aplica a los
// pedidos, no solo a la rotacion.
function krBloqueada(id) {
  try {
    const d = JSON.parse(readFileSync('/var/sub-wave/blocklist.json', 'utf-8'));
    return new Set(d.ids || []).has(id);
  } catch {
    return false;
  }
}

async function resolveRequest(entry) {
  const { requester, text } = entry;
  const resolved = ({ ack, track, queuePosition }) => {
    entry.status = 'resolved';
    entry.ack = ack || null;
    entry.track = track || null;
    entry.queuePosition = typeof queuePosition === 'number' ? queuePosition : null;
  };
  const failed = (message) => {
    entry.status = 'failed';
    entry.message = message;
  };

  if (!(await dj.pedidoApto(requester, text))) {
    queue.log('request', `pedido rechazado por el filtro (id ${entry.id.slice(0, 8)})`);
    return failed('No pudimos poner ese pedido. Escribe solo la canción y el artista.');
  }

  let ctx;
  try {
    ctx = await getFullContext();
  } catch (err) {
    queue.log('error', `getFullContext for request failed: ${err.message}`);
    ctx = {};
  }

  // Roll the session if a show/mood boundary has passed since the last track
  // change, then post the request as a single `event` turn. Doing it here —
  // before any resolution path — means the agent, the "more like this"
  // shortcut and the stateless cascade all share one event turn, so the
  // session never carries an orphan event with no DJ reply.
  try {
    await session.maybeRoll(ctx);
    const cur = queue.current?.track || null;
    session.appendTurn({
      role: 'event', kind: 'request',
      text: `Listener "${requester}" requests: "${text}"`
        + (cur ? ` (currently playing "${cur.title}" by ${cur.artist}${cur.id ? ` [id: ${cur.id}]` : ''})` : ''),
    });
  } catch (err) {
    queue.log('error', `Session update for request failed: ${err.message}`);
  }

  // 0. "more like this" — never let it through the generic search path, it's a
  // meta-instruction about the current track, not a query. Pick another song
  // by the current/last artist and skip the LLM match.
  const isMoreLikeThis = /^more\s+like\s+this[.!?]?$/i.test(text);
  if (isMoreLikeThis) {
    const reference = queue.current || queue.history[0];
    const refArtist = reference?.track?.artist;
    if (!refArtist) {
      return failed(`Nothing's playing yet — tell me what you're after instead.`);
    }
    // Requests stay near-unfiltered — 2h is enough to skip the song still
    // ringing in their ears without blocking a re-request from earlier today.
    const recentIds = queue.recentlyPlayedIds(2);
    const pick = await pickByArtistAndSort({
      artistName: refArtist, sort: null, scope: 'song', recentIds,
    });
    if (!pick) {
      return failed(`Couldn't find more from ${refArtist} in the crates.`);
    }
    if (krBloqueada(pick.id)) {
      queue.log('request', `pedido bloqueado por la lista familiar: ${pick.title}`);
      return failed(`Esa canción no la ponemos en Kultura, ${requester}. Prueba con otra 🙏`);
    }
    const introScript = await dj.generateIntro({
      track: pick,
      context: ctx,
      requestedBy: requester,
      requestText: text,
      recap: queue.getDjRecap(),
      recentTracks: queue.getRecentTracks(),
      recentOpeners: queue.getRecentOpeners(),
    });
    await queue.push({
      track: pick, requestedBy: requester, intent: 'more_like_this', introScript,
      introKind: 'dj-speak',
    });
    session.appendTurn({
      role: 'dj', kind: 'request',
      text: introScript || `More from ${refArtist}, coming up.`,
      meta: { trackId: pick.id, requester },
    });
    return resolved({
      ack: `More from ${refArtist}, coming up.`,
      track: { title: pick.title, artist: pick.artist },
      queuePosition: queue.upcoming.length,
    });
  }

  // Conversational DJ agent — when enabled it searches the library itself with
  // the discovery tools and writes the intro, posting the request into the
  // live session. On any failure, fall through to the stateless matcher
  // cascade below so a request is never dropped.
  try {
    const agentRes = await djAgent.runRequest(queue, ctx, { requester, text });
    if (agentRes) {
      queue.log('request', `agent resolved: ${agentRes.track.title} — ${agentRes.track.artist}`);
      return resolved({
        ack: agentRes.ack,
        track: agentRes.track,
        queuePosition: queue.upcoming.length,
      });
    }
  } catch (err) {
    queue.log('error', `DJ agent request failed: ${err.message} — falling back`);
  }

  // 1. LLM matches intent — pass current track so vibe queries can be
  // interpreted against what's actually on-air ("match this energy",
  // "something slower than this", etc.).
  const currentTrack = queue.current?.track || null;
  const matched = await dj.matchRequest(text, {
    listenerName: requester,
    nowPlaying: currentTrack,
  });
  queue.log('intent', `"${text}" → ${matched.intent || '(no intent)'}`, {
    mood: matched.mood,
    scope: matched.scope,
    sort: matched.sort,
    artist: matched.artist,
    language: matched.language,
    searchTerms: matched.search_terms,
  });

  // Requests stay near-unfiltered — see /more-like-this comment above.
  const recentIds = queue.recentlyPlayedIds(2);
  await library.load();

  // Helper: pick a fresh random item from a pool, preferring non-recents.
  const randomFresh = (pool: any[]) => {
    if (!pool || pool.length === 0) return null;
    const fresh = pool.filter((s: any) => s?.id && !recentIds.has(s.id));
    const choose = fresh.length > 0 ? fresh : pool;
    return choose[Math.floor(Math.random() * choose.length)] || null;
  };

  let pick: any = null;
  let pickSource: string | null = null;

  // A specific song title was named if any search term differs from the
  // artist name. Without one, an artist request is a bare "play <artist>".
  const artistLc = (matched.artist || '').toLowerCase().trim();
  const namedSongTitle = (matched.search_terms || []).some((t: string) =>
    t && typeof t === 'string' && t.toLowerCase().trim() && t.toLowerCase().trim() !== artistLc
  );

  // KR_EXACT_MATCH ----------------------------------------------------------
  // Kultura: pone la cancion pedida con TOLERANCIA — typos (fuzzy) y titulos
  // parciales (por palabras). Puntua el TITULO limpio contra el texto crudo del
  // pedido. Si no hay buena coincidencia, sigue el cascade normal.
  const krNorm = (x: any) => String(x || '').toLowerCase().normalize('NFD')
    .replace(/[̀-ͯ]/g, '').replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim();
  const krClean = (t: any) => krNorm(String(t || '')
    .replace(/\([^)]*\)/g, ' ').replace(/\[[^\]]*\]/g, ' ')
    .replace(/\S*(www|mp3teca|vacilon|\.com|\.net)\S*/gi, ' '));
  const krLev = (a: string, b: string) => {
    const m = a.length, n = b.length; if (!m) return n; if (!n) return m;
    let p = Array.from({ length: n + 1 }, (_, i) => i);
    for (let i = 1; i <= m; i++) { let prev = p[0]; p[0] = i;
      for (let j = 1; j <= n; j++) { const t = p[j];
        p[j] = Math.min(p[j] + 1, p[j - 1] + 1, prev + (a[i - 1] === b[j - 1] ? 0 : 1)); prev = t; } }
    return p[n];
  };
  if (!pick) {
    const krStop = new Set(['de','del','la','el','los','las','y','con','a','feat','ft','un','una','pon','ponme','quiero','escuchar','oir','cancion','tema','reproduce','dale','por','favor','me','que','algo','esa','ese','lo']);
    const krReq = krNorm(text);
    const krArtW = new Set(krNorm(matched.artist || '').split(' ').filter((w: string) => w.length >= 3));
    const krReqW = krReq.split(' ').filter((w: string) => w.length >= 3 && !krStop.has(w) && !krArtW.has(w));
    const krWM = (tw: string) => krReqW.some((rw: string) => rw === tw
      || (tw.length >= 5 && rw.length >= 5 && krLev(tw, rw) <= 2)
      || (tw.length >= 4 && rw.length >= 4 && (rw.indexOf(tw) === 0 || tw.indexOf(rw) === 0)));
    const allW = (text + ' ' + (matched.search_terms || []).join(' ') + ' ' + (matched.artist || ''))
      .split(/\s+/).map((w: string) => krNorm(w)).filter((w: string) => w.length >= 3 && !krStop.has(w));
    const queries = Array.from(new Set([text, (matched.search_terms || []).join(' '), ...allW]
      .map((q: any) => String(q || '').trim()).filter((q: string) => q)));
    let krCands: any[] = [];
    for (const q of queries) {
      try { krCands = krCands.concat(await subsonic.search(q, { songCount: 25 })); } catch (e) {}
      if (krCands.length > 250) break;
    }
    const krSeen = new Set();
    krCands = krCands.filter((x: any) => x && x.id && !krSeen.has(x.id) && krSeen.add(x.id));
    const krArtist = krNorm(matched.artist || '');
    const krScored = krCands.map((x: any) => {
      const tt = krClean(x.title), ar = krNorm(x.artist);
      const ttW = tt.split(' ').filter((w: string) => w.length >= 3 && !krStop.has(w));
      let sc = 0;
      const ttSoloArtista = ttW.length > 0 && ttW.every((w: string) => krArtW.has(w));
      if (ttSoloArtista) sc = 0;
      else if (tt && tt === krReq) sc = 100;
      else if (tt && tt.length >= 4 && krReq.indexOf(tt) >= 0) sc = 85;
      else if (ttW.length) {
        const m = ttW.filter(krWM).length, cov = m / ttW.length;
        if ((ttW.length === 1 && m === 1) || (m >= 2 && cov >= 0.5) || cov >= 0.7) sc = Math.round(40 + cov * 50);
      }
      if (sc > 0 && ar) {
        if (krArtist && (ar.indexOf(krArtist) >= 0 || krArtist.indexOf(ar) >= 0)) sc += 15;
        else if (krReq.indexOf(ar) >= 0) sc += 10;
      }
      return { x, sc };
    }).filter((r: any) => r.sc >= 70).sort((a: any, b: any) => b.sc - a.sc);
    if (krScored.length) { pick = krScored[0].x; pickSource = 'exact-title'; }
  }
  // KR_EXACT_MATCH end ------------------------------------------------------

  // KR_HONESTO ---------------------------------------------------------------
  // Si el oyente nombro una CANCION especifica y el matcher exacto no la
  // encontro, NO caemos al cascade de abajo (esta pensado para vibras y
  // generos, e "inventa" un pick cualquiera). Con artista conocido: otra del
  // mismo artista, dicha con honestidad. Sin artista o sin stock: rechazo
  // con la verdad para que el oyente pida otra.
  let krSubstitute = false;
  if (!pick && namedSongTitle) {
    if (matched.artist) {
      pick = await pickByArtistAndSort({
        artistName: matched.artist, sort: null, scope: matched.scope, recentIds,
      });
      if (pick) {
        // searchArtists es laxo (Queen -> Ivy Queen): valida que el artista
        // del pick sea el pedido (igual, o prefijo en limite de palabra,
        // p.ej. "juan luis guerra" vs "Juan Luis Guerra 4.40").
        const ka = krNorm(matched.artist), pa = krNorm(pick.artist);
        const esElMismo = pa === ka || pa.indexOf(ka + ' ') === 0 || ka.indexOf(pa + ' ') === 0;
        if (esElMismo) { pickSource = 'kr-sustituto-artista'; krSubstitute = true; }
        else { pick = null; }
      }
    }
    if (!pick) {
      queue.log('miss', `KR_HONESTO: "${text}" no esta en la biblioteca`);
      return failed(`Esa no la tengo todav\u00eda, ${requester} \ud83d\ude4f Prueba con otra canci\u00f3n, o dime solo el artista y te pongo algo suyo.`);
    }
  }
  // KR_HONESTO end -----------------------------------------------------------

  // 2a. Artist path — resolve the artist's albums and pick a track. Used for
  // "latest/oldest album by X", album requests, AND bare "play <artist>"
  // requests with no song title: walking artist → albums → songs reaches the
  // whole catalogue, where a flat search3 only sees the top ~25 hits.
  if (!pick && matched.artist && (matched.sort || matched.scope === 'album' || !namedSongTitle)) {
    pick = await pickByArtistAndSort({
      artistName: matched.artist,
      sort: matched.sort,
      scope: matched.scope,
      recentIds,
    });
    if (pick) pickSource = 'artist-sort';
  }

  // 2b. Genre path — match the listener's genre against the library's real
  // genre tags. search3 can't query genre, so route through getSongsByGenre.
  if (!pick && matched.genre) {
    const genre = await resolveGenre(matched.genre);
    if (genre) {
      try {
        const songs = await subsonic.getSongsByGenre(genre, { count: 100 });
        pick = randomFresh(songs);
        if (pick) pickSource = `genre:${genre}`;
      } catch (err) {
        queue.log('error', `genre pick failed: ${err.message}`);
      }
    }
  }

  // 2b-bis. Language path — "play something Turkish" (issue #349). Language
  // isn't a Subsonic field, so try it as a genre tag first (highest
  // precision: "turkish" → "Turkish Pop"), then as a plain search term in
  // case the word shows up in artist/album/title. Misses fall through to the
  // remaining pick sources like every other step.
  if (!pick && matched.language) {
    const genre = await resolveGenre(matched.language);
    if (genre) {
      try {
        const songs = await subsonic.getSongsByGenre(genre, { count: 100 });
        pick = randomFresh(songs);
        if (pick) pickSource = `language-genre:${genre}`;
      } catch (err) {
        queue.log('error', `language genre pick failed: ${err.message}`);
      }
    }
    if (!pick) {
      try {
        const r = await subsonic.search(matched.language, { songCount: 25 });
        pick = randomFresh(r);
        if (pick) pickSource = `language-search:${matched.language}`;
      } catch (err) {
        queue.log('error', `language search pick failed: ${err.message}`);
      }
    }
  }

  // 2c. Search by terms — artist names / song titles only (the system prompt
  // routes genres and vibes elsewhere; defensively drop a term that equals
  // the mood, genre, or language string). A random page offset means repeated
  // requests for the same artist don't always cycle the same top-25 search3 hits.
  if (!pick) {
    const terms = (matched.search_terms || []).filter((t: string) => {
      if (!t || typeof t !== 'string') return false;
      if (matched.mood && t.toLowerCase() === matched.mood.toLowerCase()) return false;
      if (matched.genre && t.toLowerCase() === matched.genre.toLowerCase()) return false;
      if (matched.language && t.toLowerCase() === matched.language.toLowerCase()) return false;
      return true;
    });
    if (terms.length > 0) {
      let candidates: any[] = [];
      for (const term of terms) {
        const songOffset = Math.floor(Math.random() * 3) * 25;
        let r = await subsonic.search(term, { songCount: 25, songOffset });
        // A deep offset can land past the end of the result set — fall back
        // to the first page so a valid query never comes back empty.
        if (r.length === 0 && songOffset > 0) {
          r = await subsonic.search(term, { songCount: 25 });
        }
        candidates = [...candidates, ...r];
      }
      const seen = new Set();
      const unique = candidates.filter((s: any) => {
        if (seen.has(s.id)) return false;
        seen.add(s.id);
        return true;
      });
      pick = randomFresh(unique);
      if (pick) pickSource = 'search';
    }
  }

  // 2d. Mood-tagged library — the right vocabulary for vibe queries. The
  // tagger writes moods like "calm", "rainy", "night" to state/moods.json;
  // matchRequest's "mood" field uses the same vocabulary.
  if (!pick && matched.mood) {
    const moodPool = library.songsByMood(matched.mood);
    pick = randomFresh(moodPool);
    if (pick) pickSource = `library-mood:${matched.mood}`;
  }

  // 2e. Similar-songs from the current track — when the listener's intent is
  // vibe-adjacent and we have something playing, Subsonic can surface
  // adjacency that wasn't captured in our local mood tags.
  if (!pick && currentTrack?.id && (matched.mood || /similar|like|match/i.test(text))) {
    try {
      const similar = await subsonic.getSimilarSongs(currentTrack.id, { count: 20 });
      pick = randomFresh(similar);
      if (pick) pickSource = 'similar-to-current';
    } catch {}
  }

  // 2f. Dominant-mood fallback — if the listener gave us nothing actionable
  // but the station has a mood for the current moment (weather/time/festival),
  // play something that fits the room rather than refusing.
  if (!pick && ctx.dominantMood) {
    const moodPool = library.songsByMood(ctx.dominantMood);
    pick = randomFresh(moodPool);
    if (pick) pickSource = `library-mood:${ctx.dominantMood}(context)`;
  }

  // 2g. Starred — operator's hand-picked favourites are always a safe pick.
  if (!pick) {
    try {
      const starred = await subsonic.getStarred();
      pick = randomFresh(starred);
      if (pick) pickSource = 'starred';
    } catch {}
  }

  if (!pick) {
    queue.log('miss', `Nothing matched "${text}"`);
    return failed(`No encontr\u00e9 nada con eso, ${requester} \ud83d\ude4f Prueba con artista y canci\u00f3n.`);
  }
  queue.log('request', `resolved via ${pickSource}: ${pick.title} — ${pick.artist}`);
  if (krBloqueada(pick.id)) {
    queue.log('request', `pedido bloqueado por la lista familiar: ${pick.title}`);
    return failed(`Esa canción no la ponemos en Kultura, ${requester}. Prueba con otra 🙏`);
  }

  // KR_PARQUEO: si la cancion es de OTRO genero y su bloque llega pronto, se
  // parquea en vez de cortar el set actual.
  const krGenPick = String(pick.genre || '').trim();
  const krGenBloque = krGeneroDelBloque();
  if (krGenPick && krGenPick !== krGenBloque) {
    const krMin = krMinutosHastaGenero(krGenPick);
    if (krMin != null && krMin > 5 && krMin <= 90) {
      const lista = krParqueoLee();
      if (lista.length < 20) {
        lista.push({
          track: pick, requester, texto: text, genero: krGenPick,
          creadoEn: Date.now(), expiraEn: Date.now() + 3 * 3600_000,
        });
        krParqueoEscribe(lista);
        queue.log('request', `parqueado para bloque ${krGenPick} (~${krMin} min): ${pick.title}`);
        return resolved({
          ack: `¡Buena esa, ${requester}! Ahora estamos en pleno bloque de ${krGenBloque.toLowerCase()}, así que te guardo "${pick.title}" de ${pick.artist} para el próximo bloque de ${krGenPick.toLowerCase()}, en ~${krMin} minutos. No te muevas 🎶`,
          track: { title: pick.title, artist: pick.artist },
          queuePosition: null,
        });
      }
    }
  }

  // 3. Generate DJ intro that mentions the request
  const introScript = await dj.generateIntro({
    track: pick,
    context: ctx,
    requestedBy: requester,
    requestText: krSubstitute
      ? `${text} [NOTA: la canci\u00f3n exacta pedida NO est\u00e1 en la biblioteca; vas a poner "${pick.title}" del mismo artista. Dilo con honestidad y buena onda: no la tienes todav\u00eda, pero mandas esta.]`
      : text,
    recap: queue.getDjRecap(),
    recentTracks: queue.getRecentTracks(),
    recentOpeners: queue.getRecentOpeners(),
  });

  // 4. Add to queue (will trigger Liquidsoap via the queue manager)
  await queue.push({
    track: pick,
    requestedBy: requester,
    intent: matched.intent,
    introScript,
    introKind: 'dj-speak',
  });
  session.appendTurn({
    role: 'dj', kind: 'request',
    text: introScript || matched.ack || `Queued "${pick.title}".`,
    meta: { trackId: pick.id, requester },
  });

  return resolved({
    ack: krSubstitute
      ? `No tengo esa exacta todav\u00eda \ud83d\ude4f pero te mando "${pick.title}" de ${pick.artist}.`
      : matched.ack,
    track: { title: pick.title, artist: pick.artist },
    queuePosition: queue.upcoming.length,
  });
}

// ---------------------------------------------------------------------------
// POST /request — listener submits a request. Validates + rate-limits
// synchronously, then returns a request id immediately and resolves in the
// background. The listener never waits on the LLM.
// ---------------------------------------------------------------------------
router.post('/request', async (req, res) => {
  if (REQUESTS_DISABLED) {
    return res.status(503).json({ success: false, message: 'Requests are temporarily closed.' });
  }

  // Zero-listener pause: a request would mean LLM work, so it's gated too.
  // Force a fresh Icecast read so a listener who just connected isn't turned
  // away on a stale cached count.
  await listeners.refresh();
  if (!listeners.djCallsAllowed()) {
    return res.status(503).json({
      success: false,
      message: "The DJ's on autopilot — requests reopen when someone's tuned in.",
    });
  }

  const rawText = typeof req.body?.text === 'string' ? req.body.text : '';
  const rawName = typeof req.body?.name === 'string' ? req.body.name : '';
  const text = rawText.trim().slice(0, REQUEST_TEXT_MAX);
  if (!text) {
    return res.status(400).json({ error: 'Empty request' });
  }
  const requester = (rawName.replace(/[\x00-\x1f\x7f]+/g, ' ').trim().slice(0, REQUEST_NAME_MAX)) || 'anon';

  const gate = checkRateLimit(clientIp(req));
  if (!gate.ok) {
    res.setHeader('Retry-After', String(gate.retryAfter));
    return res.status(429).json({
      success: false,
      message: `Easy there — try again in ${gate.retryAfter}s.`,
      retryAfter: gate.retryAfter,
    });
  }

  pruneRequests();
  const id = randomUUID();
  const entry: any = {
    id,
    status: 'pending',
    requester,
    text,
    ack: null,
    track: null,
    queuePosition: null,
    message: null,
    createdAt: Date.now(),
  };
  requests.set(id, entry);
  queue.log('request', `${requester}: "${text}" (id ${id.slice(0, 8)})`);
  webhooks.notify('request.received', { requestedBy: requester, text });

  // Hand the listener a receipt and let go of the connection. The booth does
  // the rest; GET /request/:id reports the outcome.
  res.status(202).json({ success: true, requestId: id, status: 'pending' });

  resolveRequest(entry).catch(err => {
    queue.log('error', `Request resolution crashed: ${err.message}`);
    entry.status = 'failed';
    entry.message = 'Something went wrong in the booth — try again.';
  });
});

// ---------------------------------------------------------------------------
// GET /request/:id — poll for the outcome of a submitted request.
// ---------------------------------------------------------------------------
router.get('/request/:id', (req, res) => {
  const entry = requests.get(req.params.id);
  if (!entry) {
    // Unknown id: either never existed, or pruned / lost to a restart. The
    // UI treats this as "stop polling" rather than an error.
    return res.status(404).json({ status: 'unknown' });
  }
  res.json({
    status: entry.status,
    success: entry.status === 'resolved',
    ack: entry.ack,
    track: entry.track,
    queuePosition: entry.queuePosition,
    message: entry.message,
  });
});
