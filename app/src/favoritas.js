// Favoritas del oyente: se guardan en el telefono, sin cuenta. Cada corazon
// suma tambien, sin datos personales, al conteo de las canciones que le gustan
// a la audiencia (/api/favorito). No reproducen nada: la licencia de la radio
// no cubre canciones a pedido, por eso la lista lleva a "Pidesela al DJ".
import AsyncStorage from "@react-native-async-storage/async-storage";
import { useEffect, useState } from "react";
import { BASE } from "./theme";

const CLAVE = "kr_favoritas";
const MAX = 300;

let lista = [];
const oyentes = new Set();
function avisar() {
  oyentes.forEach((f) => { try { f(lista); } catch (e) {} });
}
const listo = AsyncStorage.getItem(CLAVE)
  .then((v) => {
    const d = JSON.parse(v || "[]");
    if (Array.isArray(d)) lista = d;
    avisar();
  })
  .catch(() => {});

const llave = (title, artist) => (String(title) + "|" + String(artist)).toLowerCase();

export function esFavorita(favs, title, artist) {
  const k = llave(title, artist);
  return favs.some((x) => llave(x.title, x.artist) === k);
}

export async function alternarFavorita(title, artist) {
  await listo;
  const ya = esFavorita(lista, title, artist);
  const k = llave(title, artist);
  lista = ya
    ? lista.filter((x) => llave(x.title, x.artist) !== k)
    : [{ title, artist, at: Date.now() }, ...lista].slice(0, MAX);
  avisar();
  AsyncStorage.setItem(CLAVE, JSON.stringify(lista)).catch(() => {});
  fetch(BASE + "/api/favorito", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ titulo: title, artista: artist, accion: ya ? "quitar" : "agregar" }),
  }).catch(() => {});
  return !ya;
}

export function useFavoritas() {
  const [l, setL] = useState(lista);
  useEffect(() => {
    const f = (n) => setL([...n]);
    oyentes.add(f);
    f(lista);
    return () => { oyentes.delete(f); };
  }, []);
  return l;
}
