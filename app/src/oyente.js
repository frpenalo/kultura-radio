// Conteo de personas que escuchan (anonimo) para el motor clasico: iPhone y un
// Android sin Media3. Con Media3 lo hace el servicio nativo (OyenteContador.kt).
// Un id al azar guardado en el telefono; avisa al sonar, cada 5 min y al parar.
// Una pausa de menos de 20 s (rebuffer, reconexion) no corta la escucha.
import AsyncStorage from "@react-native-async-storage/async-storage";
import { Platform } from "react-native";
import { BASE } from "./theme";

const CADA_MS = 5 * 60 * 1000;
const GRACIA_MS = 20 * 1000;

function idNuevo() {
  let n = "";
  while (n.length < 24) n += Math.random().toString(36).slice(2);
  return n.slice(0, 24);
}

let id = null;
const listo = AsyncStorage.getItem("kr_oyente")
  .then((v) => {
    if (/^[a-z0-9]{16,40}$/.test(v || "")) { id = v; return; }
    id = idNuevo();
    return AsyncStorage.setItem("kr_oyente", id);
  })
  .catch(() => { if (!id) id = idNuevo(); });

function avisar(ev) {
  listo.then(() => {
    fetch(BASE + "/api/oyente", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id, p: Platform.OS === "ios" ? "ios" : "android", ev }),
    }).catch(() => {});
  });
}

let sonando = false;
let reloj = null;
let finPendiente = null;

export function estadoRadio(suena) {
  if (suena) {
    if (finPendiente) { clearTimeout(finPendiente); finPendiente = null; }
    if (sonando) return;
    sonando = true;
    avisar("inicio");
    reloj = setInterval(() => avisar("sigue"), CADA_MS);
    return;
  }
  if (!sonando || finPendiente) return;
  finPendiente = setTimeout(() => {
    finPendiente = null;
    sonando = false;
    clearInterval(reloj);
    avisar("fin");
  }, GRACIA_MS);
}
