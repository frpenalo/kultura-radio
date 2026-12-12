// Aviso de actualizacion: una vez por apertura, unos segundos despues de
// arrancar para que la pantalla y la radio carguen primero.
// iPhone y Android igual: el servidor (pwa/actualizar.json, claves "ios" y
// "android") dice la ultima version y la minima. Debajo de la ultima, aviso que
// se puede cerrar (una vez por version); debajo de la minima, aviso sin "Ahora no".
// En Android, "Actualizar" abre la actualizacion de Google Play dentro de la app;
// si Play no la ofrece todavia, abre la pagina de Kultura en Play Store.
import { Alert, Linking, Platform } from "react-native";
import AsyncStorage from "@react-native-async-storage/async-storage";
import { requireOptionalNativeModule } from "expo-modules-core";
import { APP_VER, BASE } from "./theme";

const KP = Platform.OS === "android" ? requireOptionalNativeModule("KulturaPlayer") : null;
const TIENDA_IOS = "itms-apps://apps.apple.com/app/id6831698657";
const TIENDA_ANDROID = "market://details?id=com.kulturaradio.app";
const TIENDA_ANDROID_WEB = "https://play.google.com/store/apps/details?id=com.kulturaradio.app";
const CLAVE_CERRADO = "kr_aviso_version";
let hecho = false;

function partes(v) {
  return String(v || "").replace(/^v/, "").split(".").map((n) => parseInt(n, 10) || 0);
}

function esMenor(a, b) {
  const x = partes(a), y = partes(b);
  for (let i = 0; i < 3; i++) {
    if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) < (y[i] || 0);
  }
  return false;
}

async function abrirTienda() {
  if (Platform.OS === "ios") {
    Linking.openURL(TIENDA_IOS).catch(() => {});
    return;
  }
  let r = "no-disponible";
  try { if (KP && KP.buscarActualizacion) r = await KP.buscarActualizacion(); } catch (e) {}
  if (r === "abierta") return;
  Linking.openURL(TIENDA_ANDROID).catch(() => Linking.openURL(TIENDA_ANDROID_WEB).catch(() => {}));
}

async function aviso() {
  try {
    const c = await (await fetch(BASE + "/actualizar.json?t=" + Date.now())).json();
    const v = c && c[Platform.OS];
    if (!v || !/\d/.test(APP_VER)) return;
    const obligatoria = !!v.minima && esMenor(APP_VER, v.minima);
    if (!obligatoria) {
      if (!v.ultima || !esMenor(APP_VER, v.ultima)) return;
      if ((await AsyncStorage.getItem(CLAVE_CERRADO)) === v.ultima) return;
    }
    const botones = obligatoria
      ? [{ text: "Actualizar", onPress: abrirTienda }]
      : [
          { text: "Ahora no", style: "cancel", onPress: () => AsyncStorage.setItem(CLAVE_CERRADO, v.ultima).catch(() => {}) },
          { text: "Actualizar", onPress: abrirTienda },
        ];
    Alert.alert(
      v.titulo || "Hay una versión nueva de Kultura",
      v.mensaje || "Actualiza la app para tener las mejoras más recientes.",
      botones,
      { cancelable: !obligatoria }
    );
  } catch (e) {}
}

export function buscarActualizacion() {
  if (hecho) return;
  hecho = true;
  setTimeout(aviso, 4000);
}
