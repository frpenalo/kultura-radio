(function () {
  "use strict";
  var $ = function (id) { return document.getElementById(id); };
  var esc = function (t) {
    return String(t == null ? "" : t).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  };
  var audio = $("audio");
  var STREAM = "/stream.mp3";
  var ICON = location.origin + "/icons/icon-512.png";
  var PLAY = '<path d="M8 5v14l11-7z"/>';
  var PAUSE = '<path d="M6 5h4v14H6zM14 5h4v14h-4z"/>';
  var CARGA = '<path d="M12 4a8 8 0 1 0 8 8h-2.4A5.6 5.6 0 1 1 12 6.4z"/>';
  var playing = false, current = "", curTab = "radio";

  var disc = $("disc"), play = $("play"), playIcon = $("playIcon");

  // Temas: los de la casa (iguales a la app) + los de themes.json. Se guardan
  // en este navegador; solo cambian los colores.
  var TEMAS = {
    oficial: { name: "Oficial", bg: "#071725", surface: "#0D2033", surface2: "#143049", cream: "#F4F7FB", muted: "rgba(244,247,251,0.55)", faint: "rgba(244,247,251,0.10)", terra: "#FF6B00", amber: "#FFB800", teal: "#FF1744" },
    noche: { name: "Noche", bg: "#0A0A0E", surface: "#15151B", surface2: "#1D1D25", cream: "#ECECF1", muted: "rgba(236,236,241,0.55)", faint: "rgba(236,236,241,0.10)", terra: "#8A7355", amber: "#C9A15A", teal: "#5A8FA3" },
    tropical: { name: "Tropical", bg: "#0C1F12", surface: "#142A1A", surface2: "#1D3A24", cream: "#F2F7E8", muted: "rgba(242,247,232,0.55)", faint: "rgba(242,247,232,0.10)", terra: "#35874A", amber: "#F7A94B", teal: "#6FBF73" },
    navidad: { name: "Navidad", bg: "#0E1613", surface: "#17241D", surface2: "#203027", cream: "#F6EFE3", muted: "rgba(246,239,227,0.55)", faint: "rgba(246,239,227,0.10)", terra: "#C0392B", amber: "#E9C46A", teal: "#3A7D5C" }
  };
  var COLORES = ["bg", "surface", "surface2", "cream", "muted", "faint", "terra", "amber", "teal"];
  var temaGuardado = "oficial";
  try { temaGuardado = localStorage.getItem("kr_theme") || "oficial"; } catch (e) {}
  var temaActual = "oficial";
  function aplicarTema(k) {
    var t = TEMAS[k];
    if (!t) return false;
    COLORES.forEach(function (c) { if (t[c]) document.documentElement.style.setProperty("--" + c, t[c]); });
    temaActual = k;
    $("mTemaN").textContent = t.name;
    pintarTemas();
    return true;
  }
  function pintarTemas() {
    var l = $("temasLista");
    l.textContent = "";
    Object.keys(TEMAS).forEach(function (k) {
      var t = TEMAS[k], b = document.createElement("button");
      b.type = "button"; b.className = "tema" + (k === temaActual ? " on" : "");
      var muestra = document.createElement("i");
      muestra.style.background = "linear-gradient(135deg," + t.amber + "," + t.terra + ")";
      b.appendChild(muestra); b.appendChild(document.createTextNode(t.name));
      b.addEventListener("click", function () {
        aplicarTema(k);
        try { localStorage.setItem("kr_theme", k); } catch (e) {}
      });
      l.appendChild(b);
    });
  }
  aplicarTema(temaGuardado) || aplicarTema("oficial");
  fetch("/themes.json?t=" + Date.now()).then(function (r) { return r.json(); }).then(function (d) {
    Object.keys(d || {}).forEach(function (k) { if (d[k] && d[k].name && d[k].bg && d[k].amber) TEMAS[k] = d[k]; });
    aplicarTema(temaGuardado) || aplicarTema(temaActual);
  }).catch(function () {});

  // Favoritas: en este navegador, sin cuenta (misma clave y forma que la app).
  // Cada corazon suma al conteo anonimo de /api/favorito; la lista no reproduce
  // nada (licencia de radio): lleva a Pedir.
  var favs = [];
  try { favs = JSON.parse(localStorage.getItem("kr_favoritas") || "[]"); } catch (e) {}
  if (!Array.isArray(favs)) favs = [];
  var npT = "", npA = "", npReal = false;
  function llaveFav(t, a) { return (String(t) + "|" + String(a)).toLowerCase(); }
  function esFav(t, a) { var k = llaveFav(t, a); return favs.some(function (x) { return llaveFav(x.title, x.artist) === k; }); }
  function alternarFav(t, a) {
    var ya = esFav(t, a), k = llaveFav(t, a);
    favs = ya ? favs.filter(function (x) { return llaveFav(x.title, x.artist) !== k; })
              : [{ title: t, artist: a, at: Date.now() }].concat(favs).slice(0, 300);
    try { localStorage.setItem("kr_favoritas", JSON.stringify(favs)); } catch (e) {}
    fetch("/api/favorito", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ titulo: t, artista: a, accion: ya ? "quitar" : "agregar" }) }).catch(function () {});
    pintarFavBtn(); pintarFavs();
  }
  function pintarFavBtn() {
    var b = $("favBtn");
    b.hidden = !npReal;
    if (!npReal) return;
    var on = esFav(npT, npA);
    b.classList.toggle("on", on);
    b.setAttribute("aria-label", on ? "Quitar de mis favoritas" : "Guardar en mis favoritas");
  }
  $("favBtn").addEventListener("click", function () { if (npReal) alternarFav(npT, npA); });
  function pintarFavs() {
    $("mFavsN").textContent = favs.length ? String(favs.length) : "";
    var c = $("favsCuerpo");
    c.textContent = "";
    if (!favs.length) {
      var vacia = document.createElement("div"); vacia.className = "card";
      var p = document.createElement("p"); p.textContent = "Toca el ♡ junto a la canción que está sonando y la guardas aquí.";
      vacia.appendChild(p); c.appendChild(vacia);
      return;
    }
    var nota = document.createElement("p");
    nota.style.cssText = "font-size:13px;color:var(--muted);margin-bottom:10px";
    nota.textContent = "Toca una para pedírsela al DJ.";
    c.appendChild(nota);
    var lista = document.createElement("div"); lista.className = "card favs"; lista.style.padding = "4px 16px";
    favs.forEach(function (x) {
      var fila = document.createElement("div"); fila.className = "row";
      var info = document.createElement("div"); info.className = "info";
      var t = document.createElement("div"); t.className = "t"; t.textContent = x.title;
      var a = document.createElement("div"); a.className = "a"; a.textContent = x.artist + " · Pídesela al DJ";
      info.appendChild(t); info.appendChild(a);
      info.addEventListener("click", function () { go("pedir"); reqText.value = x.title + " de " + x.artist; });
      var q = document.createElement("button"); q.type = "button"; q.className = "quitar";
      q.setAttribute("aria-label", "Quitar de mis favoritas"); q.innerHTML = '<i class="ti ti-heart-broken"></i>';
      q.addEventListener("click", function () { alternarFav(x.title, x.artist); });
      fila.appendChild(info); fila.appendChild(q); lista.appendChild(fila);
    });
    c.appendChild(lista);
    var comp = document.createElement("button"); comp.type = "button"; comp.className = "btn-install";
    comp.innerHTML = '<i class="ti ti-share"></i>Compartir mi lista';
    comp.addEventListener("click", function () {
      var texto = "🎶 Mis favoritas de Kultura Radio:\n" + favs.slice(0, 30).map(function (x) { return "• " + x.title + " · " + x.artist; }).join("\n") +
        "\n\n📲 Escúchala gratis: https://kulturaradio.com/app";
      if (navigator.share) navigator.share({ title: "Mis favoritas de Kultura", text: texto }).catch(function () {});
      else if (navigator.clipboard) navigator.clipboard.writeText(texto).then(function () { comp.lastChild.textContent = "Lista copiada"; }).catch(function () {});
    });
    c.appendChild(comp);
  }
  pintarFavs();

  // Mas: menu y sus pantallas (como en la app).
  function verMas(id) {
    ["masInicio", "masFavs", "masTemas", "masRedes", "masAyuda"].forEach(function (x) { $(x).hidden = x !== id; });
    window.scrollTo(0, 0);
  }
  $("mFavs").addEventListener("click", function () { pintarFavs(); verMas("masFavs"); });
  $("mTemas").addEventListener("click", function () { pintarTemas(); verMas("masTemas"); });
  $("mAyuda").addEventListener("click", function () { verMas("masAyuda"); });
  $("mRedes").addEventListener("click", function () { verMas("masRedes"); });
  document.querySelectorAll(".volver").forEach(function (b) { b.addEventListener("click", function () { verMas("masInicio"); }); });
  $("ayReporte").addEventListener("click", function () {
    location.href = "mailto:hola@kulturaradio.com?subject=" + encodeURIComponent("Problema con la web de Kultura") +
      "&body=" + encodeURIComponent("Cuéntanos qué pasó:\n\n\n---\nWeb · " + navigator.userAgent);
  });

  var starting = false, wantPlay = false;
  // Redes sociales desde redes.json (cambiar una red = editar el servidor) y
  // boton de compartir la app (Web Share con fallback a copiar el link).
  // Canal "Tu voz en Kultura" (WhatsApp): se enciende desde participa.json
  // cuando el numero este activo; cero rebuilds.
  fetch("/participa.json").then(function (r) { return r.json(); }).then(function (c) {
    if (!c || !c.activo || !c.numero) return;
    var b = $("vozBtn");
    b.hidden = false;
    b.addEventListener("click", function () {
      location.href = "https://wa.me/" + c.numero.replace(/\D/g, "") +
        "?text=" + encodeURIComponent(c.mensaje || "Hola Kultura");
    });
  }).catch(function () {});
    // "Apoya a Kultura" (Stripe, monto libre): se enciende desde apoya.json.
  fetch("/apoya.json").then(function (r) { return r.json(); }).then(function (c) {
    if (!c || !c.activo || !c.url) return;
    var b = $("apoyaBtn");
    b.hidden = false;
    b.addEventListener("click", function () { window.open(c.url, "_blank", "noopener"); });
  }).catch(function () {});
  fetch("/redes.json").then(function (r) { return r.json(); }).then(function (d) {
    var redes = (d && d.redes) || [];
    if (!redes.length) return;
    var row = $("socialRow");
    redes.forEach(function (r) {
      var a = document.createElement("a");
      a.className = "fila"; a.href = r.url; a.target = "_blank"; a.rel = "noopener";
      var ico = document.createElement("i"); ico.className = "ti ti-brand-" + r.id;
      var nom = document.createElement("span"); nom.textContent = r.nombre;
      var fl = document.createElement("i"); fl.className = "ti ti-chevron-right";
      a.appendChild(ico); a.appendChild(nom); a.appendChild(fl);
      row.appendChild(a);
    });
    $("mRedes").hidden = false;
  }).catch(function () {});
  $("shareBtn").addEventListener("click", function () {
    var texto = "🎶 ¡Te recomiendo Kultura Radio!\nLa música latina que nos conecta con nuestras raíces.\n🎧 Salsa, bachata, merengue y mucho más.\nKULTURA RADIO. La que nos une. ❤️\n📲 Escúchala gratis:";
    var url = "https://kulturaradio.com/app";
    if (navigator.share) {
      navigator.share({ title: "Kultura Radio", text: texto, url: url }).catch(function () {});
    } else {
      navigator.clipboard.writeText(texto + " " + url).then(function () {
        $("shareAck").textContent = "Link copiado: pégalo donde quieras."; $("shareAck").classList.add("show");
      }).catch(function () {});
    }
  });

  // Geo: la licencia (Live365) cubre US/CA/UK/MX; fuera de ahi no se reproduce.
  var geoOk = true;
  fetch("/api/geo").then(function (r) { return r.json(); }).then(function (g) {
    if (g && g.permitido === false) {
      geoOk = false;
      // fuera de licencia: si el play le gano a esta respuesta, se apaga
      if (wantPlay || playing) {
        stop();
        alert("Kultura Radio solo está disponible en Estados Unidos, Canadá, Reino Unido y México por licencias de música.");
      }
    }
  }).catch(function () {});
  // Fuentes de stream desde el servidor: primario (Live365, para que los oyentes
  // cuenten en sus reportes y licencias) y respaldo (nuestro VPS). Van las dos desde
  // el principio por si el toque llega antes que la config. Solo una falla real pasa
  // a la otra, y tras 15 min en el respaldo el próximo arranque vuelve a Live365.
  var srcs = ["https://streaming.live365.com/a21141", STREAM], srcIdx = 0, respaldoDesde = 0;
  var intento = 0, contada = false, toqueTs = 0, esperaReloj = null;
  fetch("/api/stream-config").then(function (r) { return r.json(); }).then(function (c) {
    var l = [];
    if (c && c.primario) l.push(c.primario);
    if (c && c.respaldo && c.respaldo !== c.primario) l.push(c.respaldo);
    if (l.length) srcs = l;
  }).catch(function () {});
  function renderPlay() {
    playIcon.innerHTML = starting ? CARGA : playing ? PAUSE : PLAY;
    play.classList.toggle("conectando", starting);
    play.classList.toggle("playing", playing && !starting);
    disc.classList.toggle("spin", playing);
    $("npLabel").textContent = starting ? "Conectando…" : "Ahora suena";
  }
  // El evento "error" y el rechazo de play() llegan los dos por la misma falla: se cuenta una vez.
  function fallo(n) {
    if (n !== intento || contada) return;
    contada = true;
    starting = false; playing = false;
    if (wantPlay && navigator.onLine !== false) {
      srcIdx++;
      respaldoDesde = srcIdx % srcs.length ? Date.now() : 0;
    }
    renderPlay();
  }
  function start() {
    if (!geoOk) {
      alert("Kultura Radio solo está disponible en Estados Unidos, Canadá, Reino Unido y México por licencias de música.");
      return;
    }
    if (respaldoDesde && Date.now() - respaldoDesde > 15 * 60000) { srcIdx = 0; respaldoDesde = 0; }
    // Conexión fresca cada vez para enganchar el borde EN VIVO del stream.
    var n = ++intento;
    contada = false;
    wantPlay = true;
    starting = true;
    renderPlay();
    try { audio.pause(); } catch (e) {}
    audio.src = srcs[srcIdx % srcs.length] + "?t=" + Date.now();
    try { audio.load(); } catch (e) {}
    clearTimeout(esperaReloj);
    esperaReloj = setTimeout(function () {
      if (n !== intento || !starting) return;
      fallo(n);
      start();
    }, 15000);
    var p = audio.play();
    if (p && p.then) {
      p.then(function () {
        if (n !== intento) return;
        starting = false; playing = true; renderPlay();
      }).catch(function (e) {
        if (n !== intento) return;
        // Interrumpido o sin permiso del navegador: no es culpa de la fuente.
        if (e && (e.name === "AbortError" || e.name === "NotAllowedError")) { starting = false; playing = false; renderPlay(); }
        else fallo(n);
      });
    } else { starting = false; renderPlay(); }
  }
  // Conteo de personas (anónimo): un id al azar por navegador; avisa al sonar,
  // cada 5 min y al parar. kulturaradio.com/?equipo=1 marca el navegador como del equipo.
  var oyenteId = "", oyenteEquipo = false, oyenteReloj = null, oyenteSuena = false;
  try {
    oyenteId = localStorage.getItem("kr_oyente") || "";
    if (/[?&]equipo=1/.test(location.search)) localStorage.setItem("kr_equipo", "1");
    oyenteEquipo = localStorage.getItem("kr_equipo") === "1";
  } catch (e) {}
  if (!/^[a-z0-9]{16,40}$/.test(oyenteId)) {
    oyenteId = "";
    while (oyenteId.length < 24) oyenteId += Math.random().toString(36).slice(2);
    oyenteId = oyenteId.slice(0, 24);
    try { localStorage.setItem("kr_oyente", oyenteId); } catch (e) {}
  }
  // La campaña por la que llegó y los avisos a Google y Meta viven en medir.js; si no cargó, la radio sigue igual.
  var medir = window.krMedir || { origen: "", evento: function () {} };
  var oyenteOrigen = medir.origen;
  document.querySelectorAll(".tiendas a").forEach(function (a) {
    a.addEventListener("click", function () { medir.evento(a.classList.contains("gp") ? "android" : "ios"); });
  });
  // Invitación a la app: a los 2 min de escuchar en la web de un teléfono, un aviso con el botón de su
  // tienda. Cerrado no vuelve en 7 días; tocado no vuelve en 60. En Safari del iPhone ya sale la tarjeta
  // oficial de Apple (meta apple-itunes-app), así que ahí no se muestra.
  var invitaAcum = 0, invitaDesde = 0, invitaReloj = null, invitaHecha = false;
  var invitaUA = navigator.userAgent;
  var invitaPlat = /android/i.test(invitaUA) ? "android" : /iphone|ipod|ipad/i.test(invitaUA) ? "ios" : "";
  var invitaSafariIOS = invitaPlat === "ios" && /safari/i.test(invitaUA) && !/crios|fxios|edgios|fban|fbav|instagram|line\//i.test(invitaUA);
  function invitaPuede() {
    if (!invitaPlat || invitaSafariIOS || invitaHecha) return false;
    if (window.matchMedia("(display-mode: standalone)").matches || navigator.standalone) return false;
    try { if (parseInt(localStorage.getItem("kr_invita_hasta") || "0", 10) > Date.now()) return false; } catch (e) {}
    return true;
  }
  function invitaGuarda(dias) {
    try { localStorage.setItem("kr_invita_hasta", String(Date.now() + dias * 86400000)); } catch (e) {}
  }
  function mostrarInvitacion() {
    invitaReloj = null;
    if (!oyenteSuena || !invitaPuede()) return;
    invitaHecha = true;
    var cod = oyenteOrigen || "directo";
    var url = invitaPlat === "ios" ? "https://apps.apple.com/us/app/kultura-radio/id6831698657"
      : "https://play.google.com/store/apps/details?id=com.kulturaradio.app&referrer=" +
        encodeURIComponent("utm_source=kulturaradio&utm_medium=web&utm_campaign=" + cod);
    var img = invitaPlat === "ios" ? '<img src="/icons/app-store-es.svg" alt="Descárgalo en el App Store">'
      : '<img src="/icons/google-play-es.png?v=2" alt="Disponible en Google Play">';
    var d = document.createElement("div");
    d.className = "invita";
    d.setAttribute("role", "dialog");
    d.setAttribute("aria-label", "Bajar la app de Kultura");
    d.innerHTML = '<button class="invita-x" type="button" aria-label="Cerrar">×</button>' +
      '<div class="invita-t">¿Te gusta Kultura?</div><div class="invita-s">Llévala en tu teléfono con un toque.</div>' +
      '<a class="invita-b" href="' + url + '" target="_blank" rel="noopener">' + img + '</a>';
    document.body.appendChild(d);
    requestAnimationFrame(function () { d.classList.add("on"); });
    d.querySelector(".invita-x").addEventListener("click", function () { invitaGuarda(7); d.remove(); });
    d.querySelector(".invita-b").addEventListener("click", function () {
      invitaGuarda(60);
      medir.evento(invitaPlat);
      setTimeout(function () { d.remove(); }, 400);
    });
  }
  function invitaEmpieza() {
    if (invitaReloj || !invitaPuede()) return;
    invitaDesde = Date.now();
    invitaReloj = setTimeout(mostrarInvitacion, Math.max(0, 120000 - invitaAcum));
  }
  function invitaPara() {
    if (!invitaReloj) return;
    clearTimeout(invitaReloj);
    invitaReloj = null;
    invitaAcum += Date.now() - invitaDesde;
  }
  function avisoOyente(ev) {
    var b = JSON.stringify({ id: oyenteId, p: "web", ev: ev, eq: oyenteEquipo ? 1 : 0, o: oyenteOrigen });
    try {
      if (navigator.sendBeacon && navigator.sendBeacon("/api/oyente", new Blob([b], { type: "application/json" }))) return;
    } catch (e) {}
    try { fetch("/api/oyente", { method: "POST", headers: { "Content-Type": "application/json" }, body: b, keepalive: true }); } catch (e) {}
  }
  function oyenteEmpieza() {
    if (oyenteSuena) return;
    oyenteSuena = true;
    avisoOyente("inicio");
    medir.evento("play");
    invitaEmpieza();
    oyenteReloj = setInterval(function () { avisoOyente("sigue"); }, 5 * 60 * 1000);
  }
  function oyenteTermina() {
    if (!oyenteSuena) return;
    oyenteSuena = false;
    clearInterval(oyenteReloj);
    avisoOyente("fin");
    invitaPara();
  }
  window.addEventListener("pagehide", oyenteTermina);

  function stop() {
    oyenteTermina();
    intento++;
    clearTimeout(esperaReloj);
    wantPlay = false;
    starting = false;
    audio.pause();
    audio.removeAttribute("src");
    try { audio.load(); } catch (e) {}
    playing = false; renderPlay();
  }
  // Live365 tarda unos segundos en sonar: un toque repetido mientras conecta no lo cancela.
  function toggle() {
    if (starting && Date.now() - toqueTs < 5000) return;
    if (playing || starting) { stop(); return; }
    toqueTs = Date.now();
    start();
  }
  play.addEventListener("click", toggle);
  audio.addEventListener("playing", function () { starting = false; playing = true; renderPlay(); oyenteEmpieza(); });
  // Solo refleja pausa real (cuando aún hay src); stop() ya limpia el estado.
  audio.addEventListener("pause", function () { if (audio.currentSrc) { playing = false; renderPlay(); oyenteTermina(); } });
  audio.addEventListener("ended", function () { playing = false; renderPlay(); oyenteTermina(); });
  audio.addEventListener("error", function () { if (audio.error) fallo(intento); });

  // Resiliencia: si el oyente QUERÍA escuchar (wantPlay) y el audio se cortó
  // (carro apagado, Bluetooth, túnel, señal), reintenta reconectar solo cuando
  // la app vuelve al frente, regresa el internet, o cada pocos segundos.
  function resumeIfWanted() {
    if (wantPlay && !starting && audio.paused && navigator.onLine) start();
  }
  document.addEventListener("visibilitychange", function () { if (!document.hidden) resumeIfWanted(); });
  window.addEventListener("online", resumeIfWanted);
  window.addEventListener("focus", resumeIfWanted);
  setInterval(resumeIfWanted, 8000);

  function setMedia(t, a) {
    if (!("mediaSession" in navigator)) return;
    var ms = navigator.mediaSession;
    var art = [{ src: ICON, sizes: "512x512", type: "image/png" }];
    // iOS a veces IGNORA el reemplazo del objeto metadata cuando la página está
    // en segundo plano / pantalla bloqueada, pero honra la MUTACIÓN del objeto
    // vivo — y en modo app instalada puede ser al revés. Hacemos AMBOS: mutar
    // el existente y luego reemplazarlo; entre las dos señales iOS repinta.
    var md = ms.metadata;
    if (md) {
      try { md.title = t; md.artist = a; md.album = "Kultura Radio"; md.artwork = art; } catch (e) {}
    }
    try {
      ms.metadata = new MediaMetadata({ title: t, artist: a, album: "Kultura Radio", artwork: art });
    } catch (e) {}
    try {
      ms.setActionHandler("play", start);
      ms.setActionHandler("pause", stop);
    } catch (e) {}
    // NOTA (jul 2026): en Safari esto actualiza la lock screen EN VIVO. En modo
    // app instalada (standalone) iOS NO repinta el Now Playing desde segundo
    // plano aunque la metadata se aplique (verificado con telemetría) — límite
    // de iOS para PWAs; la solución real es el wrap nativo (Capacitor) o HLS
    // con metadata incrustada.
  }

  var PERIODS = { "early-morning": "Mañana", morning: "Mañana", midday: "Mediodía", afternoon: "Tarde", "drive-time": "Tarde", evening: "Noche", "late-evening": "Noche", night: "Noche", "after-hours": "Madrugada", late: "Madrugada" };
  function chip(icon, txt) { return '<span class="chip"><i class="ti ' + icon + '"></i>' + txt + "</span>"; }

  var lastPoll = 0;
  function poll() {
    lastPoll = Date.now();
    fetch("/api/now-playing", { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        var np = (d && d.nowPlaying) || {}, ctx = (d && d.context) || {};
        var live = !!np.live;
        var t = np.title || "Kultura Radio", a = np.artist || "la que nos une";
        // Badge "EN VIVO" cuando un DJ humano toma el aire (Liquidsoap marca
        // live:true en el now-playing). Barato de togglear en cada poll.
        var onair = $("onair"), lbl = $("npLabel");
        if (onair) onair.style.display = live ? "inline-flex" : "none";
        if (lbl) lbl.style.display = live ? "none" : "";
        if (t !== current) {
          current = t;
          // Fundido: se apaga, cambia el texto y vuelve a aparecer (.np-cambia en index.html).
          var npEls = [$("npTitle"), $("npArtist")];
          npEls.forEach(function (el) { el.classList.add("np-cambia"); });
          setTimeout(function () {
            $("npTitle").textContent = t; $("npArtist").textContent = a;
            npEls.forEach(function (el) { el.classList.remove("np-cambia"); });
          }, 350);
         
        }
        // Re-afirmar la metadata en CADA poll (no solo al cambiar): con la
        // pantalla bloqueada iOS puede ignorar una escritura puntual; la
        // repetición (~15s, montada sobre el heartbeat de timeupdate) le da
        // oportunidades continuas de repintar la lock screen.
        setMedia(t, a);
        npT = t; npA = a; npReal = !!np.title && np.title !== "Kultura Radio" && !live;
        pintarFavBtn();
        var time = ctx.time || {}, w = ctx.weather || {}, chips = "";
        if (time.period) chips += chip("ti-clock-hour-4", PERIODS[time.period] || time.period);
        if (np.album) chips += chip("ti-disc", esc(np.album.replace("Kultura Radio - ", "")));
        if (w.temp != null) chips += chip("ti-temperature", w.temp + "°" + (w.tempUnit || "F"));
        $("chips").innerHTML = chips;
        $("dot").classList.add("on"); $("liveTxt").textContent = "en vivo";
      })
      .catch(function () { $("dot").classList.remove("on"); $("liveTxt").textContent = "sin señal"; });
  }
  poll(); setInterval(poll, 15000);
  // iOS congela los timers con la pantalla bloqueada, pero 'timeupdate' del audio
  // sigue disparando mientras suena en segundo plano → lo usamos para refrescar
  // la canción en la lock screen (Media Session) aunque el setInterval esté dormido.
  audio.addEventListener("timeupdate", function () {
    if (Date.now() - lastPoll > 12000) poll();
  });
  // Al arrancar, refresca de una para que la lock screen muestre lo correcto.
  audio.addEventListener("playing", poll);

  function fmtHora(h) {
    var x = h % 12 || 12;
    return x + (h < 12 ? ":00 am" : ":00 pm");
  }
  function loadParrilla() {
    fetch("/api/programa", { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (d.ahora) {
          $("showName").textContent = d.ahora.nombre;
          $("showDesc").textContent = d.ahora.desc;
        }
        var html = "", ahoraId = d.ahora && d.ahora.id;
        (d.hoy_lista || []).forEach(function (x) {
          var on = x.id === ahoraId;
          html += '<div class="row"><div class="info"><div class="t"' +
            (on ? ' style="color:var(--amber)"' : '') + '>' + esc(x.nombre) +
            (on ? ' \u00b7 en el aire' : '') + '</div><div class="a">' +
            fmtHora(x.desde) + ' \u2013 ' + fmtHora(x.hasta) + '</div></div></div>';
        });
        $("parrillaHoy").innerHTML = html;
      })
      .catch(function () {});
  }

  function loadProgram() {
    fetch("/api/state", { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        var up = (d && d.upcoming) || [], html = "";
        if (!up.length) html = '<p style="color:var(--muted);font-size:13px">El DJ está eligiendo lo que viene…</p>';
        for (var i = 0; i < Math.min(up.length, 6); i++) {
          var s = up[i];
          html += '<div class="row"><div class="n">' + (i + 1) + '</div><div class="info"><div class="t">' +
            esc(s.title || "—") + '</div><div class="a">' + esc(s.artist || "") + "</div></div></div>";
        }
        $("upcoming").innerHTML = html;
      })
      .catch(function () { $("upcoming").innerHTML = '<p style="color:var(--muted);font-size:13px">No se pudo cargar.</p>'; });
  }

  // Tab navigation
  var tabs = document.querySelectorAll(".tab");
  // Cintillo de patrocinio: lo maneja patrocinio.json en el servidor. Vista = la
  // primera vez que cada patrocinador se muestra en la pestana Radio por visita.
  // La ronda va por reloj (igual para todos): quien entra ve el turno que corre en ese
  // momento. "Anunciate" (vacio) es un turno mas cuando hay patrocinadores.
  var patro = $("patro"), patroCfg = null, patroVistos = {};
  function patroRotarMs() { return Math.max(8, patroCfg.rotar_s || 20) * 1000; }
  function patroTurnos() { return (patroCfg.patrocinadores || []).concat([null]); }
  function patroAhora() {
    var t = patroTurnos();
    return t[Math.floor(Date.now() / patroRotarMs()) % t.length];
  }
  function patroMetrica(id, ev) {
    fetch("/api/patrocinio", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: id, ev: ev, p: "web" }) }).catch(function () {});
  }
  function patroPintar() {
    if (!patroCfg) return;
    var x = patroAhora();
    var id = x ? x.id : "vacio";
    var link = x ? x.link : (patroCfg.vacio || {}).link;
    if (!/^https:\/\//.test(link || "")) { patro.style.display = "none"; return; }
    patro.textContent = "";
    var ico;
    if (x && x.logo) { ico = document.createElement("img"); ico.src = x.logo; ico.alt = ""; }
    else { ico = document.createElement("span"); ico.className = "pl"; ico.textContent = x ? (x.nombre || "?").charAt(0) : "K"; }
    var txt = document.createElement("span"); txt.className = "pt";
    if (x) {
      var fila = document.createElement("span"); fila.className = "pn";
      var nom = document.createElement("b"); nom.textContent = x.nombre;
      var et = document.createElement("span"); et.className = "pe"; et.textContent = "Patrocinio";
      fila.appendChild(nom); fila.appendChild(et);
      var oferta = document.createElement("span"); oferta.className = "po"; oferta.textContent = x.texto;
      txt.appendChild(fila); txt.appendChild(oferta);
    } else {
      txt.textContent = (patroCfg.vacio.texto || "Tu negocio aquí") + " · ";
      var cta = document.createElement("span"); cta.className = "pa"; cta.textContent = patroCfg.vacio.cta || "Anúnciate";
      txt.appendChild(cta);
    }
    patro.appendChild(ico); patro.appendChild(txt);
    patro.href = link;
    patro.onclick = function () { patroMetrica(id, "toque"); };
    patro.style.display = "";
    if (curTab === "radio" && !patroVistos[id]) { patroVistos[id] = 1; patroMetrica(id, "vista"); }
  }
  fetch("/patrocinio.json?t=" + Date.now()).then(function (r) { return r.json(); }).then(function (d) {
    if (!d || !d.activo) return;
    patroCfg = d; patroPintar();
    if (patroTurnos().length > 1) {
      var ms = patroRotarMs();
      setTimeout(function () { patroPintar(); setInterval(patroPintar, ms); }, ms - (Date.now() % ms) + 50);
    }
  }).catch(function () {});

  function go(name) {
    curTab = name;
    if (name === "radio") patroPintar();
    document.querySelectorAll(".screen").forEach(function (s) { s.classList.toggle("active", s.getAttribute("data-tab") === name); });
    tabs.forEach(function (b) { b.classList.toggle("active", b.getAttribute("data-go") === name); });
    window.scrollTo(0, 0);
    if (name === "programa") { loadProgram(); loadParrilla(); }
    if (name === "pedir") refreshReqState(true);
    if (name === "mas") verMas("masInicio");
  }
  tabs.forEach(function (b) { b.addEventListener("click", function () { go(b.getAttribute("data-go")); }); });

  // Request — espera por dispositivo para no saturar la programacion (1 cada 15 min).
  var reqText = $("reqText"), reqAck = $("reqAck"), reqName = $("reqName"), reqSend = $("reqSend");
  var REQ_COOLDOWN_MS = 15 * 60 * 1000;
  try { reqName.value = localStorage.getItem("kr_name") || ""; } catch (e) {}
  function reqCooldownLeft() {
    var last = 0;
    try { last = parseInt(localStorage.getItem("kr_last_req") || "0", 10) || 0; } catch (e) {}
    return Math.max(0, REQ_COOLDOWN_MS - (Date.now() - last));
  }
  function refreshReqState(showMsg) {
    var left = reqCooldownLeft();
    reqSend.disabled = left > 0;
    reqSend.style.opacity = left > 0 ? "0.5" : "";
    if (left > 0 && showMsg) {
      var m = Math.ceil(left / 60000);
      reqAck.style.display = "block"; reqAck.style.color = "var(--muted)";
      reqAck.textContent = "Ya pediste tu canción 🎶 Puedes pedir otra en " + m + (m === 1 ? " minuto." : " minutos.");
    }
  }
  // El intérprete del sistema lee "repite X" como "repetir la canción actual" y
  // bota el título. Normalizamos "repite/vuelve a poner/otra vez X" → "pon X".
  function normReq(t) {
    var m = t.match(/^\s*(rep[ií]te(?:me|la|lo)?|rep[eé]te(?:la|lo)?|vuelve a poner|ponme de nuevo|ponme otra vez|otra vez|de nuevo|dale otra vez)\s+(.+)$/i);
    return (m && m[2]) ? "pon " + m[2].trim() : t.trim();
  }
  reqSend.addEventListener("click", function () {
    if (reqCooldownLeft() > 0) { refreshReqState(true); return; }
    var text = normReq(reqText.value.trim()); if (!text) return;
    var name = reqName.value.trim();
    try { localStorage.setItem("kr_name", name); } catch (e) {}
    if (!name) name = "mi gente";
    reqAck.style.display = "block"; reqAck.style.color = "var(--muted)"; reqAck.textContent = "Enviando al DJ…";
    fetch("/api/request", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text: text, name: name }) })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (d && d.requestId) {
          reqText.value = "";
          try { localStorage.setItem("kr_last_req", String(Date.now())); } catch (e) {}
          refreshReqState(false);
          pollReq(d.requestId, 0);
        } else { reqAck.style.color = "var(--amber)"; reqAck.textContent = (d && d.message) || "Dale play primero para pedir 🎧"; }
      })
      .catch(function () { reqAck.style.color = "var(--amber)"; reqAck.textContent = "No se pudo enviar, intenta de nuevo."; });
  });
  // Cuenta regresiva viva mientras estas en la pestana Pedir.
  setInterval(function () {
    if (curTab !== "pedir") return;
    var inCd = reqCooldownLeft() > 0;
    var showing = reqAck.textContent.indexOf("Ya pediste") === 0;
    if (inCd) refreshReqState(showing);
    else if (showing) { reqAck.textContent = ""; reqAck.style.display = "none"; reqSend.disabled = false; reqSend.style.opacity = ""; }
  }, 30000);
  function pollReq(id, n) {
    if (n > 12) { reqAck.style.color = "var(--teal)"; reqAck.textContent = "¡Va para ti! Suena en un rato. 🎶"; return; }
    fetch("/api/request/" + id, { cache: "no-store" }).then(function (r) { return r.json(); }).then(function (d) {
      if (d && d.ack) { reqAck.style.color = "var(--teal)"; reqAck.textContent = d.ack; }
      else if (d && d.status === "failed") { reqAck.style.color = "var(--amber)"; reqAck.textContent = d.message || "No la encontré, prueba con otra."; }
      else setTimeout(function () { pollReq(id, n + 1); }, 2000);
    }).catch(function () { setTimeout(function () { pollReq(id, n + 1); }, 2000); });
  }

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", function () { navigator.serviceWorker.register("/sw.js").catch(function () {}); });
  }
})();
