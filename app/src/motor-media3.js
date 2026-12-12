// Motor de audio Media3 (modules/kultura-player): ExoPlayer + MediaSession de
// Google. Android maneja el foco de audio (llamadas, otras apps), la
// desconexion de Bluetooth/audifonos y los botones del carro, y el modulo nos
// dice POR QUE se pauso. Aqui no se adivina con rafagas: una pausa del oyente
// (en la app, el carro o la pantalla de bloqueo) se respeta siempre. Lo que si
// se reintenta es lo que el oyente no pidio: cortes del stream y atascos.
import { requireOptionalNativeModule } from "expo-modules-core";
import { APP_VER, BASE, STREAM, ARTWORK } from "./theme";

const KP = requireOptionalNativeModule("KulturaPlayer");
export const disponible = !!KP;
const PAQUETE = "com.kulturaradio.app";

// Fuentes: primario (Live365, donde cuentan los oyentes y las licencias) y
// respaldo (nuestro VPS). Mismo criterio que el motor clasico.
let fuentes = ["https://streaming.live365.com/a21141", STREAM];
let fuenteIdx = 0;
let configOk = false;
function leerConfig() {
  if (configOk) return;
  fetch(BASE + "/api/stream-config")
    .then((r) => r.json())
    .then((c) => {
      const l = [];
      if (c && c.primario) l.push(c.primario);
      if (c && c.respaldo && c.respaldo !== c.primario) l.push(c.respaldo);
      if (l.length) { fuentes = l; configOk = true; }
    })
    .catch(() => {});
}
leerConfig();

const sesion = Math.random().toString(36).slice(2, 10);
export const sesionId = sesion;
function reporte(ev, extra) {
  fetch(BASE + "/api/telemetria", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ev, v: APP_VER, p: "android", m: "media3", s: sesion, f: fuenteIdx % fuentes.length, ...(extra || {}) }),
  }).catch(() => {});
}

let wantPlay = false;
let lastMeta = null;
let reintento = null;   // reconexion programada tras un corte o un atasco
let vigia = null;       // vigila que la carga no se quede colgada
let caidas = [];        // cortes del stream en los ultimos 2 minutos
let respaldoDesde = 0;  // desde cuando estamos en la fuente de respaldo
let ultimoArranque = 0;
let suprimido = false;  // llamada o nota de voz: Media3 la retoma solo

// Atraso: lo que el audio se quedo atras del vivo desde la ultima conexion fresca. Cada atasco corto
// o pausa que reanuda el sistema sigue desde el bufer viejo y suma su silencio; la carga inicial no
// cuenta (esa engancha el vivo). Se corrige reconectando cuando cambia la cancion.
const ATRASO_MAX = 10000;
let atraso = 0;
let calladoDesde = 0;
let conexionSono = false;
function medirAtraso(sonando) {
  const t = Date.now();
  if (sonando) {
    if (calladoDesde) atraso += t - calladoDesde;
    calladoDesde = 0;
    conexionSono = true;
  } else if (conexionSono && !calladoDesde) calladoDesde = t;
}
function atrasoActual() {
  return atraso + (calladoDesde ? Date.now() - calladoDesde : 0);
}
function conexionFresca() {
  atraso = 0;
  calladoDesde = 0;
  conexionSono = false;
}

let est = { sonando: false, cargando: false };
const oyentes = new Set();
function avisar(e) {
  est = e;
  oyentes.forEach((f) => { try { f(est); } catch (x) {} });
}
export function suscribir(f) {
  oyentes.add(f);
  return { remove: () => oyentes.delete(f) };
}
export function estado() { return est; }

function limpiarTimers() {
  if (reintento) { clearTimeout(reintento); reintento = null; }
  if (vigia) { clearTimeout(vigia); vigia = null; }
}

function cambiarFuente(motivo) {
  fuenteIdx++;
  caidas = [];
  respaldoDesde = fuenteIdx % fuentes.length ? Date.now() : 0;
  reporte("cambio-fuente", { motivo });
}

function arrancar() {
  ultimoArranque = Date.now();
  conexionFresca();
  const m = lastMeta || {};
  // Conexion fresca cada vez para enganchar el borde EN VIVO del stream.
  return KP.reproducir(
    fuentes[fuenteIdx % fuentes.length] + "?t=" + Date.now(),
    m.title || "Kultura Radio",
    m.artist || "la que nos une",
    m.art || ARTWORK
  ).catch(() => {});
}

// Corte o atasco: se cuenta solo si al vencer la espera SIGUE sin sonar; dos
// en 2 minutos pasan a la otra fuente.
function programarReintento(motivo, error) {
  if (reintento) return;
  reintento = setTimeout(() => {
    reintento = null;
    if (!wantPlay || est.sonando) return;
    const t = Date.now();
    caidas = caidas.filter((x) => t - x < 120000);
    caidas.push(t);
    reporte(motivo === "buffer" ? "rescate-buffer" : "corte", { n: caidas.length, ...(error ? { error } : {}) });
    if (caidas.length >= 2) cambiarFuente(motivo === "buffer" ? "buffer" : "cortes");
    arrancar();
  }, caidas.length >= 3 ? 8000 : 2000);
}

function alEstado(e) {
  if (e.tipo === "latido") {
    avisar({ ...est });
    return;
  }
  const sonando = !!e.sonando;
  medirAtraso(sonando);
  avisar({ sonando, cargando: !sonando && e.estado === "buffering" && !!e.quiere });
  if (sonando) {
    // Play desde la pantalla de bloqueo o el carro re-arma la intencion.
    wantPlay = true;
    suprimido = false;
    limpiarTimers();
    return;
  }
  if (!wantPlay) return;
  if (e.tipo === "error" || e.estado === "ended") {
    programarReintento("corte", e.error || e.estado);
    return;
  }
  if (!e.quiere) {
    // Pausa con su motivo, dicho por Android.
    if (e.razon === "ruido") reporte("pausa-ruido");             // se desconecto el Bluetooth o los audifonos
    else if (e.razon === "foco") reporte("cede-otra-app");       // otra app tomo el audio para quedarse
    else reporte("pausa", { origen: e.origen === PAQUETE ? "app" : e.origen || "" });
    wantPlay = false;
    limpiarTimers();
    return;
  }
  if (e.suprimido) {
    if (!suprimido) { suprimido = true; reporte("interrupcion", { motivo: "foco-temporal" }); }
    limpiarTimers();
    return;
  }
  if (e.estado === "buffering") {
    // Atascado cargando (cambio de WiFi a datos en el carro): a los 20 s se
    // reconecta; si ya paso antes, con la otra fuente.
    if (!vigia) {
      vigia = setTimeout(() => {
        vigia = null;
        if (wantPlay && !est.sonando && !suprimido) programarReintento("buffer");
      }, 20000);
    }
    return;
  }
  if (e.estado === "idle" && Date.now() - ultimoArranque > 6000) programarReintento("corte");
}

if (KP) KP.addListener("estado", alEstado);

export async function startStream(meta) {
  wantPlay = true;
  if (meta) lastMeta = meta;
  leerConfig();
  limpiarTimers();
  // Tras 15 min en el respaldo, el proximo arranque vuelve a Live365.
  if (respaldoDesde && Date.now() - respaldoDesde > 15 * 60000) {
    fuenteIdx = 0;
    respaldoDesde = 0;
    caidas = [];
    reporte("vuelta-primario");
  }
  return arrancar();
}

export function stopStream() {
  if (wantPlay) reporte("stop");
  wantPlay = false;
  suprimido = false;
  limpiarTimers();
  avisar({ sonando: false, cargando: false });
  KP.detener().catch(() => {});
}

export function reanudarSiQuiere() {
  if (wantPlay && !est.sonando && !suprimido && !reintento) arrancar();
}

export function updateNowPlaying(title, artist, art) {
  const cambio = !!(lastMeta && title && lastMeta.title !== title);
  lastMeta = { title, artist, art };
  if (est.sonando) KP.metadatos(title || "Kultura Radio", artist || "la que nos une", art || ARTWORK).catch(() => {});
  // Cambio de cancion con el audio atrasado: se salta al vivo justo en la frontera.
  if (cambio && wantPlay && est.sonando && atrasoActual() > ATRASO_MAX) {
    reporte("resincroniza", { atraso: Math.round(atrasoActual() / 1000) });
    arrancar();
  }
}

// Dedicatorias: la radio se calla para que el microfono no capture la musica
// y vuelve sola al terminar si estaba sonando.
let resumeAfterRec = false;
export async function enterRecordMode() {
  resumeAfterRec = est.sonando || est.cargando;
  stopStream();
}
export async function exitRecordMode() {
  if (resumeAfterRec) {
    resumeAfterRec = false;
    startStream().catch(() => {});
  }
}
