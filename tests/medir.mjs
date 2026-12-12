import fs from "fs"; import vm from "vm"; import assert from "assert";
const src = fs.readFileSync(new URL("../pwa/medir.js", import.meta.url),"utf8");
function abrir({url="/", ls={}, ss={}, tz="America/New_York", gpc}={}) {
  const beacons=[], scripts=[];
  const st=o=>({getItem:k=>o[k]??null,setItem:(k,v)=>{o[k]=String(v)}});
  const w={ history:{state:null,replaceState(a,b,u){w.url=u}}, location:{hash:"",pathname:"/",search:url.includes("?")?url.slice(url.indexOf("?")).split("#")[0]:""}, localStorage:st(ls), sessionStorage:st(ss),
    navigator:{globalPrivacyControl:gpc, sendBeacon:(u,b)=>{beacons.push(b.t);return true}}, Blob:class{constructor(a){this.t=a[0]}},
    document:{createElement:()=>({}),head:{appendChild:s=>scripts.push(s.src)}}, Intl:{DateTimeFormat:()=>({resolvedOptions:()=>({timeZone:tz})})},
    Date, JSON, RegExp, decodeURIComponent, String };
  w.window=w; vm.createContext(w); vm.runInContext(src,w);
  const ga=()=>(w.dataLayer||[]).map(a=>[...a]), fb=()=>(w.fbq?w.fbq.queue:[]).map(a=>[...a]);
  return {w,ls,ss,beacons,scripts,ga,fb};
}
let t;
t=abrir(); assert.equal(t.scripts.length,2); assert.equal(t.beacons.length,0);
assert.deepEqual(t.fb()[0],["set","autoConfig",false,"1722107619360934"]); assert.deepEqual(t.fb()[2],["track","PageView"]);
t.w.krMedir.evento("play"); t.w.krMedir.evento("play");
assert.equal(t.ga().filter(x=>x[1]==="escuchar_radio").length,1); assert.equal(t.fb().filter(x=>x[1]==="EscucharRadio").length,1);
t.w.krMedir.evento("ios"); assert.deepEqual(JSON.parse(t.beacons[0]),{c:"directo",ev:"ios"});
t=abrir({url:"/?c=FB-une"}); assert.equal(t.ls.kr_origen,"fb-une"); assert.deepEqual(JSON.parse(t.beacons[0]),{c:"fb-une",ev:"visita"});
assert.equal(t.w.url,"/?c=FB-une&utm_source=facebook&utm_medium=paid_social&utm_campaign=fb-une");
t=abrir({url:"/?c=fb-une",ls:t.ls,ss:t.ss}); assert.equal(t.beacons.length,0);
t=abrir({url:"/?c=fb-org"}); assert.equal(t.w.url,"/?c=fb-org&utm_source=facebook&utm_medium=social&utm_campaign=fb-org");
t=abrir({url:"/?utm_source=instagram&utm_campaign=lanzamiento&c=ig-lan"}); assert.equal(JSON.parse(t.beacons[0]).c,"ig-lan"); assert.equal(t.w.url,undefined);
t=abrir({url:"/?utm_source=instagram&utm_campaign=lanzamiento"}); assert.equal(JSON.parse(t.beacons[0]).c,"lanzamiento");
t=abrir({url:"/?c=otro",ls:{kr_origen:"fb-une"}}); assert.equal(t.w.krMedir.origen,"fb-une"); assert.equal(JSON.parse(t.beacons[0]).c,"otro");
t=abrir({url:"/?c=%E0%A4%A"}); assert.equal(t.beacons.length,0); assert.ok(t.w.krMedir);
for (const o of [{gpc:true},{tz:"Europe/London"},{url:"/?equipo=1"},{ls:{kr_equipo:"1"}}]) { t=abrir(o); assert.equal(t.scripts.length,0); t.w.krMedir.evento("play"); t.w.krMedir.evento("android"); assert.equal(t.beacons.length,1); }
console.log("medir.js: todo bien");
