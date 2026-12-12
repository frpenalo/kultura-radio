// Medición de la web pública: campañas (Curador), Google Analytics 4 y píxel de Meta.
// No se carga en el Curador, la cabina, los reportes ni el formulario de la cuña.
// Nunca mandar aquí nombres, teléfonos, textos de oyentes ni canciones.
(function () {
  var GA = "G-NHYXGN5CJF", PIXEL = "1722107619360934";

  function leer(k) { try { return localStorage.getItem(k) || ""; } catch (e) { return ""; } }
  function param(n) {
    var m = location.search.match(new RegExp("[?&]" + n + "=([^&#]*)"));
    if (!m) return "";
    try { return decodeURIComponent(m[1].replace(/\+/g, " ")); } catch (e) { return ""; }
  }

  // Campaña: ?c= manda sobre utm_campaign. Se recuerda la primera por la que llegó este navegador
  // y la visita cuenta una vez por sesión.
  var c = (param("c") || param("utm_campaign")).toLowerCase().replace(/[^a-z0-9_-]/g, "").slice(0, 40);
  var origen = leer("kr_origen");
  function visita(cod, ev) {
    var b = JSON.stringify({ c: cod, ev: ev });
    try {
      if (navigator.sendBeacon && navigator.sendBeacon("/api/visita", new Blob([b], { type: "application/json" }))) return;
    } catch (e) {}
    try { fetch("/api/visita", { method: "POST", headers: { "Content-Type": "application/json" }, body: b, keepalive: true }); } catch (e) {}
  }
  if (c) {
    if (!origen) { origen = c; try { localStorage.setItem("kr_origen", c); } catch (e) {} }
    var vista = false;
    try { vista = !!sessionStorage.getItem("kr_visita_" + c); sessionStorage.setItem("kr_visita_" + c, "1"); } catch (e) {}
    if (!vista) visita(c, "visita");
  }

  // Google y Meta no se cargan para el equipo, con la señal Global Privacy Control ni en Europa
  // (allí las cookies de medición piden permiso previo).
  var zona = "";
  try { zona = Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch (e) {}
  var terceros = !(/[?&]equipo=1/.test(location.search) || leer("kr_equipo") === "1" ||
    navigator.globalPrivacyControl === true || /^Europe\//.test(zona));

  var EVENTOS = {
    play: function () { gtag("event", "escuchar_radio"); fbq("trackCustom", "EscucharRadio"); },
    ios: function () { gtag("event", "tocar_tienda", { tienda: "ios" }); fbq("trackCustom", "TocarTienda", { tienda: "ios" }); },
    android: function () { gtag("event", "tocar_tienda", { tienda: "android" }); fbq("trackCustom", "TocarTienda", { tienda: "android" }); },
    anunciante: function () { gtag("event", "generate_lead"); fbq("track", "Lead"); }
  };
  var hechos = {};
  window.krMedir = {
    origen: origen,
    // play cuenta una vez por carga de la página: cada reconexión del audio vuelve a avisar.
    evento: function (ev) {
      if (ev === "ios" || ev === "android") visita(origen || "directo", ev);
      if (!terceros || (ev === "play" && hechos.play)) return;
      hechos[ev] = 1;
      try { EVENTOS[ev](); } catch (e) {}
    }
  };
  if (!terceros) return;

  function cargar(src) { var s = document.createElement("script"); s.async = true; s.src = src; document.head.appendChild(s); }

  window.dataLayer = window.dataLayer || [];
  window.gtag = function () { window.dataLayer.push(arguments); };
  gtag("js", new Date());
  // Google manda la primera visita antes de leer estas órdenes, por eso la campaña de un enlace ?c=
  // se completa en la dirección misma y no en config.
  gtag("consent", "default", { ad_storage: "denied", ad_user_data: "denied", ad_personalization: "denied", analytics_storage: "granted" });
  gtag("set", { allow_google_signals: false, allow_ad_personalization_signals: false });
  if (param("c") && c && !param("utm_source")) {
    var p = c.split("-")[0];
    var medio = !/^(fb|ig)-/.test(c) ? "enlace" : /-org\b/.test(c) ? "social" : "paid_social";
    try {
      history.replaceState(history.state, "", location.pathname + location.search + "&utm_source=" +
        ({ fb: "facebook", ig: "instagram" }[p] || p) + "&utm_medium=" + medio + "&utm_campaign=" + c + location.hash);
    } catch (e) {}
  }
  gtag("config", GA);
  cargar("https://www.googletagmanager.com/gtag/js?id=" + GA);

  var n = window.fbq = function () { n.callMethod ? n.callMethod.apply(n, arguments) : n.queue.push(arguments); };
  window._fbq = window._fbq || n;
  n.push = n; n.loaded = true; n.version = "2.0"; n.queue = [];
  // Sin autoConfig, Meta no recoge por su cuenta los botones que se tocan ni los datos de la página.
  fbq("set", "autoConfig", false, PIXEL);
  fbq("init", PIXEL);
  fbq("track", "PageView");
  cargar("https://connect.facebook.net/en_US/fbevents.js");
})();
