// Runs the Verse page's atmosphere renderer outside a browser and reports what it drew.
// usage: node atmosphere_harness.js <index.html> <reduced-motion: true|false> <weather>
const fs = require("fs"), vm = require("vm");
const [file, rm, weather] = process.argv.slice(2);
const html = fs.readFileSync(file, "utf8");
const start = html.indexOf("function spawn(kind,E)"), endMark = "cx.restore();}", end = html.indexOf(endMark, html.indexOf("function drawAtmos("));
if (start < 0 || end < 0) { console.error("atmosphere code not found"); process.exit(2); }
const calls = [];
const grad = { addColorStop() {} };
const cx = new Proxy({}, {
  get: (t, k) => k === "createLinearGradient" || k === "createRadialGradient" ? () => grad
    : typeof k === "string" && !(k in t) ? (...a) => { calls.push([k, ...a.map(v => typeof v === "number" ? +v.toFixed(3) : String(v))]); } : t[k],
  set: (t, k, v) => { t[k] = v; return true; },
});
const ATM = { weather, prev: "clear", light: "night", prevLight: "night", k: 0, lk: 0, energy: .6, tE: .6, flash: 0, parts: [], ripples: [{ t: 0 }] };
const box = { RM: rm === "true", W: 800, H: 600, cx, ATM, Math, calls,
  LIGHT_TINT: new Proxy({}, { get: () => ["#101020", .5, "#000010"] }),
  hex2rgb: () => [1, 2, 3], hashStr: s => [...s].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7) };
vm.createContext(box);
vm.runInContext(html.slice(start, end + endMark.length), box);
const frames = [];
let t = 0;
for (let f = 0; f < 40; f++) { calls.length = 0; t += 0.016; vm.runInContext(`drawAtmos(${t},0.016)`, box); frames.push(JSON.stringify(calls)); }
console.log(JSON.stringify({ particles: ATM.parts.length, ripples: ATM.ripples.length,
  framesIdentical: frames.slice(1).every(f => f === frames[1]), drewEllipse: frames.some(f => f.includes('"ellipse"')) }));
