// Google Cast (Android): mandar la radio a un TV o bocina con Chromecast.
// En iPhone no se carga el modulo (alli se usa AirPlay del sistema).
import { useEffect, useRef } from "react";
import { Platform } from "react-native";
import { BASE } from "./theme";
import { estaSonando, startStream, stopStream } from "./player";

const GC = Platform.OS === "android" ? require("react-native-google-cast") : null;
const SIN_TV = { hay: false, conectado: false, nombre: "", sonando: false, alternar() {} };

async function fuentes() {
  try {
    const c = await (await fetch(BASE + "/api/stream-config")).json();
    const l = [c && c.primario, c && c.respaldo].filter(Boolean);
    if (l.length) return [...new Set(l)];
  } catch (e) {}
  return [BASE + "/stream.mp3"];
}

function cargar(client, url) {
  return client.loadMedia({
    autoplay: true,
    mediaInfo: {
      contentUrl: url,
      contentType: "audio/mpeg",
      streamType: GC.MediaStreamType.LIVE,
      // La metadata del TV es fija: una cancion puesta aqui quedaria vieja.
      metadata: {
        type: "musicTrack",
        title: "Kultura Radio",
        artist: "La que nos une · en vivo",
        images: [{ url: BASE + "/icons/icon-512.png" }],
      },
    },
  });
}

// Va en la raiz de la app: la sesion con el TV sigue aunque cambies de pestana.
export function useTV() {
  if (!GC) return SIN_TV;
  const estado = GC.useCastState();
  const device = GC.useCastDevice();
  const client = GC.useRemoteMediaClient();
  const status = GC.useMediaStatus();
  const sonabaAntes = useRef(false);
  const habia = useRef(false);
  const lista = useRef([]);
  const intento = useRef(0);

  // Al conectar: el telefono calla y el TV toma la radio. Al desconectar:
  // vuelve al telefono si estaba sonando antes de transmitir.
  useEffect(() => {
    if (!client) {
      if (habia.current) {
        habia.current = false;
        if (sonabaAntes.current) startStream().catch(() => {});
      }
      return;
    }
    if (!habia.current) sonabaAntes.current = estaSonando();
    habia.current = true;
    stopStream();
    intento.current = 0;
    fuentes().then((l) => {
      lista.current = l;
      cargar(client, l[0]).catch(() => {});
    });
  }, [client]);

  // Si el TV no logra abrir una fuente, prueba la siguiente (Live365 / nuestro servidor).
  useEffect(() => {
    if (!client || !status) return;
    if (status.playerState === GC.MediaPlayerState.IDLE && status.idleReason === GC.MediaPlayerIdleReason.ERROR &&
        intento.current + 1 < lista.current.length) {
      intento.current += 1;
      cargar(client, lista.current[intento.current]).catch(() => {});
    }
  }, [client, status]);

  const conectado = estado === GC.CastState.CONNECTED;
  const st = status && status.playerState;
  return {
    hay: !!estado && estado !== GC.CastState.NO_DEVICES_AVAILABLE,
    conectado,
    nombre: conectado && device ? device.friendlyName || "" : "",
    sonando: conectado && (st === GC.MediaPlayerState.PLAYING || st === GC.MediaPlayerState.BUFFERING || st === GC.MediaPlayerState.LOADING),
    alternar() {
      if (!client) return;
      if (st === GC.MediaPlayerState.PLAYING || st === GC.MediaPlayerState.BUFFERING) client.pause().catch(() => {});
      else if (st === GC.MediaPlayerState.PAUSED) client.play().catch(() => {});
      else cargar(client, lista.current[intento.current] || BASE + "/stream.mp3").catch(() => {});
    },
  };
}

export function elegirTV() {
  if (GC) GC.CastContext.showCastDialog().catch(() => {});
}
