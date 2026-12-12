// Reproductor de Kultura: elige el motor de audio y le presenta a la app una
// sola cara. Motores: el clasico (expo-audio) y Media3 (nativo de Google).
// En Android siempre Media3; el clasico queda para iPhone (Media3 es solo de
// Android) y para un Android donde el modulo nativo no cargue.
import { useEffect, useState } from "react";
import * as clasico from "./motor-expo";
import * as media3 from "./motor-media3";
import { estadoRadio } from "./oyente";

let motor = media3.disponible ? media3 : clasico;

let est = { sonando: false, cargando: false };
const oyentes = new Set();
function reenviar(desde) {
  return (e) => {
    if (desde !== motor) return;
    est = e;
    oyentes.forEach((f) => { try { f(est); } catch (x) {} });
  };
}
clasico.suscribir(reenviar(clasico));
// Con Media3 el conteo de oyentes lo hace el servicio nativo; aqui solo el motor clasico.
clasico.suscribir((e) => { if (motor === clasico) estadoRadio(!!e.sonando); });
media3.suscribir(reenviar(media3));

export const motorListo = Promise.resolve();

export function motorActual() {
  return motor === media3 ? "media3" : "clasico";
}

export async function startStream(meta) {
  await motorListo;
  return motor.startStream(meta);
}
export function stopStream() { return motor.stopStream(); }
export function reanudarSiQuiere() { return motor.reanudarSiQuiere(); }
export function updateNowPlaying(title, artist, art) { return motor.updateNowPlaying(title, artist, art); }
export function enterRecordMode() { return motor.enterRecordMode(); }
export function exitRecordMode() { return motor.exitRecordMode(); }
export function estaSonando() { return est.sonando; }
export function sesionActual() { return motor.sesionId; }

// Latido: cada cambio de estado y, mientras suena, uno periodico (segundo
// plano incluido) para refrescar el now-playing.
export function onLatido(f) {
  oyentes.add(f);
  return { remove: () => oyentes.delete(f) };
}

export function useEstadoRadio() {
  const [e, setE] = useState(est);
  useEffect(() => {
    const f = (n) => setE((p) => (p.sonando === n.sonando && p.cargando === n.cargando ? p : n));
    oyentes.add(f);
    return () => { oyentes.delete(f); };
  }, []);
  return e;
}
