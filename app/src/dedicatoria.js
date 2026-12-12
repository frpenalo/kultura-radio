// Dedicatoria con cancion ($0.99): compra consumible de Google Play / App Store.
// El servidor verifica la compra y responde "compra": "usada" cuando la
// dedicatoria quedo aprobada; solo entonces se cierra la transaccion. Si la
// moderacion la rechaza, la compra queda guardada para regrabar sin pagar otra
// vez (Android reembolsa solo una compra que no se consume en 3 dias).
import { useEffect, useRef, useState } from "react";
import AsyncStorage from "@react-native-async-storage/async-storage";

let IAP = null;
try { IAP = require("expo-iap"); } catch (e) {}

export const PRODUCTO = "com.kulturaradio.dedicatoria";
const CLAVE = "kr_dedi_compra";
const ESPERA_MAX = 5 * 60 * 1000;
const SIN_TIENDA = { disponible: false, precio: "$0.99", pendiente: null, comprar: async () => null, cerrar: async () => {} };

const propia = (p) => !!(p && p.productId === PRODUCTO && p.purchaseToken);

export function useDedicatoria() {
  // IAP no cambia mientras corre la app: el orden de los hooks es estable.
  if (!IAP) return SIN_TIENDA;
  return useTienda();
}

function useTienda() {
  const [pendiente, setPendiente] = useState(null);
  const espera = useRef(null);

  const suelta = (p) => {
    if (espera.current) { espera.current(p); espera.current = null; }
  };
  const guardar = (p) => {
    setPendiente(p);
    AsyncStorage.setItem(CLAVE, JSON.stringify(p)).catch(() => {});
  };

  const { connected, products, fetchProducts, requestPurchase, finishTransaction,
    getAvailablePurchases, availablePurchases } = IAP.useIAP({
    onPurchaseSuccess: (p) => {
      if (!propia(p)) return;
      guardar(p);
      suelta(p);
    },
    onPurchaseError: () => suelta(null),
  });

  useEffect(() => {
    AsyncStorage.getItem(CLAVE).then((v) => { if (v) setPendiente(JSON.parse(v)); }).catch(() => {});
  }, []);

  useEffect(() => {
    if (!connected) return;
    fetchProducts({ skus: [PRODUCTO] }).catch(() => {});
    getAvailablePurchases().catch(() => {});
  }, [connected]);

  // Una compra pagada que no alcanzo a usarse (la app se cerro, se cayo la senal)
  // vuelve a aparecer aqui y queda lista para la proxima dedicatoria.
  useEffect(() => {
    const p = (availablePurchases || []).find(propia);
    if (p && !pendiente) guardar(p);
  }, [availablePurchases]);

  const prod = (products || []).find((x) => x.id === PRODUCTO);

  async function comprar() {
    if (pendiente) return pendiente;
    if (!connected) return null;
    const resultado = new Promise((res) => {
      espera.current = res;
      setTimeout(() => suelta(null), ESPERA_MAX);
    });
    try {
      await requestPurchase({
        request: { apple: { sku: PRODUCTO }, google: { skus: [PRODUCTO] } },
        type: "in-app",
      });
    } catch (e) {
      suelta(null);
    }
    return resultado;
  }

  async function cerrar(p) {
    setPendiente(null);
    AsyncStorage.removeItem(CLAVE).catch(() => {});
    try { await finishTransaction({ purchase: p, isConsumable: true }); } catch (e) {}
  }

  return { disponible: connected && !!prod, precio: (prod && prod.displayPrice) || "$0.99", pendiente, comprar, cerrar };
}
