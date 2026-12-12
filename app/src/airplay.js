// AirPlay (iPhone): mandar la radio a una bocina o TV AirPlay. El audio lo
// mueve iOS; aqui solo se detecta si hay aparatos cerca y se abre el selector.
// En Android no existe (alli esta Google Cast, src/tv.js).
import { useEffect, useState } from "react";
import { Platform, StyleSheet } from "react-native";
import { requireNativeViewManager, requireOptionalNativeModule } from "expo-modules-core";

const AP = Platform.OS === "ios" ? requireOptionalNativeModule("KulturaAirplay") : null;
const Selector = AP ? requireNativeViewManager("KulturaAirplay") : null;
const NADA = { hay: false, nombre: "" };

export function useAirPlay() {
  const [e, setE] = useState(() => {
    try { return AP ? AP.estado() : NADA; } catch (x) { return NADA; }
  });
  useEffect(() => {
    if (!AP) return;
    const sub = AP.addListener("cambio", setE);
    try { setE(AP.estado()); } catch (x) {}
    return () => sub.remove();
  }, []);
  return e;
}

// Va encima de la fila: el toque lo recibe el boton de Apple.
export function AirPlayToque() {
  return Selector ? <Selector style={StyleSheet.absoluteFill} /> : null;
}
