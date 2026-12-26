/* Gemeinsame, DOM-unabhängige Mathematik für Oberfläche und Web Worker. */
"use strict";
const LIVE_SIMULATIONEN = 10000;
const tendenz = (h, g) => (h > g ? 0 : h === g ? 1 : 2);
function poissonPmf(k, l) {
  let p = Math.exp(-l);
  for (let i = 1; i <= k; i++) p *= l / i;
  return p;
}

function matrix(lam, mu, rho = 0, n = 10) {
  const m = [];
  let s = 0;
  for (let i = 0; i <= n; i++) {
    m.push([]);
    for (let j = 0; j <= n; j++) {
      let v = poissonPmf(i, lam) * poissonPmf(j, mu);
      if (i === 0 && j === 0) v *= Math.max(1 - lam * mu * rho, 1e-9);
      if (i === 0 && j === 1) v *= Math.max(1 + lam * rho, 1e-9);
      if (i === 1 && j === 0) v *= Math.max(1 + mu * rho, 1e-9);
      if (i === 1 && j === 1) v *= Math.max(1 - rho, 1e-9);
      m[i].push(v); s += v;
    }
  }
  return m.map((z) => z.map((v) => v / s));
}

function tendenzAus(m) {
  const t = [0, 0, 0];
  m.forEach((z, i) => z.forEach((v, j) => { t[tendenz(i, j)] += v; }));
  return t;
}

function passeAn(m, ziel) {
  const alt = tendenzAus(m);
  return m.map((z, i) => z.map((v, j) => { const k = tendenz(i, j); return alt[k] > 0 ? v * ziel[k] / alt[k] : v; }));
}

function geschaetzteMinute(anstoss) {
  const min = (Date.now() - new Date(anstoss).getTime()) / 60000;
  if (min < 0) return 0;
  if (min <= 47) return min;
  if (min <= 62) return 45;               // Halbzeitpause
  return Math.min(min - 17, 93);
}

function liveMatrix(p, erg, minute) {
  const [h, g] = erg;
  const zeit = Math.max(0, Math.min(1, minute / 90));
  const n = Math.max(10, h + 8, g + 8);
  const basis = matrix(p.lam, p.mu, p.rho, n);
  const m = p.p ? passeAn(basis, p.p) : basis;
  const beobachtet = (total, k) => {
    if (total < k) return 0;
    let komb = 1;
    for (let j = 1; j <= k; j++) komb *= (total - j + 1) / j;
    return komb * Math.pow(zeit, k) * Math.pow(1 - zeit, total - k);
  };
  const rest = Array.from({length: n + 1}, (_, i) =>
    Array.from({length: n + 1}, (_, j) =>
      i + h <= n && j + g <= n
        ? m[i+h][j+g] * beobachtet(i+h, h) * beobachtet(j+g, g) : 0));
  const sum = rest.flat().reduce((a,b) => a+b, 0);
  return sum > 0 && Number.isFinite(sum) ? rest.map(row => row.map(v => v / sum))
    : matrix(p.lam * (1-zeit), p.mu * (1-zeit), 0, n);
}

function liveMinute(sp) {
  const letzte = Math.max(0, ...(sp.tore || []).map(g => Number(g.minute) || 0));
  return Math.max(geschaetzteMinute(sp.anstoss), letzte);
}

function simuliere(d) {
  const ids = Object.keys(d.teams).map(Number);
  const idx = Object.fromEntries(ids.map((id, i) => [id, i]));
  const T = ids.length, N = LIVE_SIMULATIONEN;
  const pkt0 = new Float64Array(T), tor0 = new Float64Array(T), geg0 = new Float64Array(T);
  // laufende Spiele NICHT als fertig zählen: Basis nur aus beendeten
  for (const s of d.spiele) {
    if (!s.beendet || !s.erg) continue;
    const h = idx[s.heim], g = idx[s.gast], [a, b] = s.erg;
    tor0[h] += a; geg0[h] += b; tor0[g] += b; geg0[g] += a;
    if (a > b) pkt0[h] += 3; else if (a < b) pkt0[g] += 3; else { pkt0[h]++; pkt0[g]++; }
  }
  // Verteilungen der offenen Spiele vorbereiten (kumulativ)
  const offen = [];
  for (const s of d.spiele) {
    if (s.beendet || !s.prognose) continue;
    const p = s.prognose;
    let m, plusH = 0, plusG = 0;
    if (s.live && s.erg) {
      m = liveMatrix(p, s.erg, liveMinute(s));
      [plusH, plusG] = s.erg;
    } else {
      m = passeAn(matrix(p.lam, p.mu, p.rho, 10), p.p);
    }
    const k = m.length, kum = new Float64Array(k * k);
    let acc = 0;
    for (let i = 0; i < k; i++) for (let j = 0; j < k; j++) { acc += m[i][j]; kum[i * k + j] = acc; }
    offen.push({ h: idx[s.heim], g: idx[s.gast], k, kum, plusH, plusG });
  }
  const platzZaehler = ids.map(() => new Float64Array(T));
  const pktSumme = new Float64Array(T);
  const pkt = new Float64Array(T), tor = new Float64Array(T), geg = new Float64Array(T);
  const ordnung = ids.map((_, i) => i);
  const schluessel = new Float64Array(T);
  for (let n = 0; n < N; n++) {
    pkt.set(pkt0); tor.set(tor0); geg.set(geg0);
    for (const o of offen) {
      const r = Math.random() * o.kum[o.kum.length - 1];
      let lo = 0, hi = o.kum.length - 1;
      while (lo < hi) { const mid = (lo + hi) >> 1; if (o.kum[mid] < r) lo = mid + 1; else hi = mid; }
      const a = Math.floor(lo / o.k) + o.plusH, b = (lo % o.k) + o.plusG;
      tor[o.h] += a; geg[o.h] += b; tor[o.g] += b; geg[o.g] += a;
      if (a > b) pkt[o.h] += 3; else if (a < b) pkt[o.g] += 3; else { pkt[o.h]++; pkt[o.g]++; }
    }
    for (let i = 0; i < T; i++) schluessel[i] = pkt[i] * 1e7 + (tor[i] - geg[i] + 500) * 1e4 + tor[i] * 10 + Math.random();
    ordnung.sort((x, y) => schluessel[y] - schluessel[x]);
    for (let r = 0; r < T; r++) platzZaehler[ordnung[r]][r]++;
    for (let i = 0; i < T; i++) pktSumme[i] += pkt[i];
  }
  const erg = {};
  ids.forEach((id, i) => {
    const plaetze = Array.from(platzZaehler[i], (c) => c / N);
    const zonen = {};
    for (const [name, pl] of Object.entries(d.zonen)) zonen[name] = pl.reduce((s, p) => s + plaetze[p - 1], 0);
    erg[id] = {
      punkte_schnitt: pktSumme[i] / N,
      platz_schnitt: plaetze.reduce((s, p, r) => s + p * (r + 1), 0),
      plaetze, zonen,
      punkte_p10: null, punkte_p90: null,
    };
  });
  return erg;
}
