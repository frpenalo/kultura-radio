// Intro de la primera apertura: un punto de luz se vuelve antena, salen las
// ondas de radio y en su centro aparece el logo con KULTURA RADIO y el lema.
// Dibujada en SVG con el logo real (sin video); tocar la salta.
import React, { useEffect, useRef } from "react";
import { Animated, Easing, Pressable, StyleSheet, Text, View, useWindowDimensions } from "react-native";
import Svg, { Circle, Defs, Line, LinearGradient, Polygon, RadialGradient, Stop } from "react-native-svg";

const BG = "#071725"; // = splash y app.json: la intro sigue al splash sin salto de color
const ONDAS = [650, 900, 1150];
const SALIDA = 3300;

const curva = (a, b, c, d) => Easing.bezier(a, b, c, d);
const paso = (v, toValue, duration, easing = Easing.linear) =>
  Animated.timing(v, { toValue, duration, easing, useNativeDriver: true });
const desde = (ms, anim) => Animated.sequence([Animated.delay(ms), anim]);

export default function Intro({ onFin }) {
  const { width, height } = useWindowDimensions();
  const k = Math.min(width, 430) / 1000; // la composicion mide 1000 unidades de ancho
  const cx = width / 2;
  const cy = height / 2 - 60 * k;

  const v = useRef({
    pO: new Animated.Value(0), pS: new Animated.Value(0.4),
    aO: new Animated.Value(0), aS: new Animated.Value(0),
    ondas: ONDAS.map(() => ({ o: new Animated.Value(0), s: new Animated.Value(0.05 / 3.2) })),
    lO: new Animated.Value(0), lS: new Animated.Value(0.55),
    mO: new Animated.Value(0), mY: new Animated.Value(1),
    eO: new Animated.Value(0), eY: new Animated.Value(1),
    fO: new Animated.Value(1),
  }).current;
  const terminado = useRef(false);
  const fin = () => {
    if (terminado.current) return;
    terminado.current = true;
    onFin();
  };

  useEffect(() => {
    const suave = Easing.out(Easing.quad);
    const anim = Animated.parallel([
      Animated.parallel([
        Animated.sequence([paso(v.pO, 1, 315, suave), Animated.delay(405), paso(v.pO, 0, 180)]),
        paso(v.pS, 1, 315, suave),
      ]),
      desde(300, Animated.parallel([
        Animated.sequence([paso(v.aO, 1, 350), Animated.delay(450), paso(v.aO, 0, 200)]),
        Animated.sequence([paso(v.aS, 1, 350, curva(0.3, 1.4, 0.5, 1)), Animated.delay(450), paso(v.aS, 0.6, 200)]),
      ])),
      ...ONDAS.map((ms, i) => desde(ms, Animated.parallel([
        Animated.sequence([paso(v.ondas[i].o, 0.95, 160), paso(v.ondas[i].o, 0, 1190, curva(0.2, 0.6, 0.35, 1))]),
        paso(v.ondas[i].s, 1, 1350, curva(0.2, 0.6, 0.35, 1)),
      ]))),
      desde(1250, Animated.parallel([
        paso(v.lO, 1, 450, suave),
        paso(v.lS, 1, 650, curva(0.2, 0.9, 0.3, 1.15)),
      ])),
      desde(1800, Animated.parallel([paso(v.mO, 1, 450, suave), paso(v.mY, 0, 450, suave)])),
      desde(2150, Animated.parallel([paso(v.eO, 1, 500, suave), paso(v.eY, 0, 500, suave)])),
    ]);
    anim.start();
    const salida = desde(SALIDA, paso(v.fO, 0, 350, Easing.in(Easing.quad)));
    salida.start(({ finished }) => finished && fin());
    return () => { anim.stop(); salida.stop(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const saltar = () => {
    if (terminado.current) return;
    paso(v.fO, 0, 200).start(() => fin());
  };

  const centrado = (w, h) => ({ position: "absolute", left: cx - w / 2, top: cy - h / 2, width: w, height: h });
  const ANTENA = 140 * k, ONDA = 640 * k, LOGO_W = 441 * k, LOGO_H = 233 * k;

  return (
    <Animated.View style={[StyleSheet.absoluteFill, { backgroundColor: BG, opacity: v.fO }]}>
      <Pressable style={StyleSheet.absoluteFill} onPress={saltar}
        accessibilityRole="button" accessibilityLabel="Kultura Radio, la que nos une" accessibilityHint="Toca para saltar la intro">
        <Animated.View style={[centrado(14 * k, 14 * k), {
          borderRadius: 7 * k, backgroundColor: "#FFD9A0", opacity: v.pO, transform: [{ scale: v.pS }] }]} />

        <Animated.View style={[centrado(ANTENA, ANTENA), { opacity: v.aO, transform: [{ scale: v.aS }] }]}>
          <Svg width={ANTENA} height={ANTENA} viewBox="430 370 140 140">
            <Defs>
              <RadialGradient id="brillo" cx="500" cy="440" r="70" gradientUnits="userSpaceOnUse">
                <Stop offset="0" stopColor="#FFB24A" stopOpacity="0.9" />
                <Stop offset="1" stopColor="#FF6B00" stopOpacity="0" />
              </RadialGradient>
              <LinearGradient id="gAntena" x1="0" y1="0" x2="0" y2="1">
                <Stop offset="0" stopColor="#FFC24A" />
                <Stop offset="1" stopColor="#FF5A14" />
              </LinearGradient>
            </Defs>
            <Circle cx="500" cy="440" r="70" fill="url(#brillo)" />
            <Polygon points="500,438 478,490 522,490" fill="url(#gAntena)" />
            <Circle cx="500" cy="434" r="9" fill="#FFE2B0" />
          </Svg>
        </Animated.View>

        {v.ondas.map((o, i) => (
          <Animated.View key={i} style={[centrado(ONDA, ONDA), {
            borderRadius: ONDA / 2, borderWidth: 2, borderColor: "#FF8A1A",
            opacity: o.o, transform: [{ scale: o.s }] }]} />
        ))}

        <Animated.View style={[centrado(LOGO_W, LOGO_H), { opacity: v.lO, transform: [{ scale: v.lS }] }]}>
          <Svg width={LOGO_W} height={LOGO_H} viewBox="160 312 712 376">
            <Defs>
              <LinearGradient id="gBarra" x1="0" y1="0" x2="0" y2="1">
                <Stop offset="0" stopColor="#EE1B2C" />
                <Stop offset="1" stopColor="#B80F2A" />
              </LinearGradient>
              <LinearGradient id="gBrazo" x1="166" y1="680" x2="555" y2="320" gradientUnits="userSpaceOnUse">
                <Stop offset="0" stopColor="#C8102C" />
                <Stop offset="0.5" stopColor="#F5561A" />
                <Stop offset="1" stopColor="#F8C400" />
              </LinearGradient>
              <LinearGradient id="gPierna" x1="290" y1="560" x2="540" y2="680" gradientUnits="userSpaceOnUse">
                <Stop offset="0" stopColor="#E61E2A" />
                <Stop offset="1" stopColor="#F7900F" />
              </LinearGradient>
            </Defs>
            <Polygon points="166,320 290,320 290,680 166,680" fill="url(#gBarra)" />
            <Polygon points="290,572 350,515 540,680 383,680" fill="url(#gPierna)" />
            <Polygon points="415,320 555,320 182,680 166,680 166,560" fill="url(#gBrazo)" />
            <Circle cx="681" cy="501" r="175" fill="none" stroke="#FFFFFF" strokeWidth="18" />
            <Line x1="681" y1="501" x2="852" y2="501" stroke="#FFFFFF" strokeWidth="15" strokeLinecap="round" />
            <Circle cx="676" cy="501" r="12" fill="#FFFFFF" />
          </Svg>
        </Animated.View>

        <View style={{ position: "absolute", left: 0, right: 0, top: cy + 150 * k, alignItems: "center" }}>
          <Animated.Text style={[st.marca, { fontSize: 62 * k, letterSpacing: 5 * k, opacity: v.mO,
            transform: [{ translateY: Animated.multiply(v.mY, 14 * k) }] }]}>KULTURA RADIO</Animated.Text>
          <Animated.Text style={[st.lema, { fontSize: 42 * k, marginTop: 12 * k, opacity: v.eO,
            transform: [{ translateY: Animated.multiply(v.eY, 14 * k) }] }]}>La que nos une</Animated.Text>
        </View>

        <Text style={st.saltar}>TOCA PARA SALTAR</Text>
      </Pressable>
    </Animated.View>
  );
}

const st = StyleSheet.create({
  marca: { fontFamily: "Outfit_700Bold", color: "#FFFFFF" },
  lema: { fontFamily: "Fraunces_600SemiBold", color: "rgba(244,247,251,0.85)" },
  saltar: { position: "absolute", bottom: 42, left: 0, right: 0, textAlign: "center", fontFamily: "Outfit_500Medium",
    fontSize: 11, letterSpacing: 1.6, color: "rgba(244,247,251,0.3)" },
});
