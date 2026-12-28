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

function frischerStand(sp) {
  const beob = sp.live_beobachtet;
  const alter = beob ? (Date.now() - new Date(beob.stand).getTime()) / 60000 : Infinity;
  return alter >= 0 && alter <= 2 && Number.isFinite(beob?.minute)
    && beob.erg?.join(":") === sp.erg?.join(":") ? beob : null;
}

function liveMinute(sp) {
  const beob = frischerStand(sp);
  if (beob) {
    return beob.status==="HT"?45:Math.max(0,Math.min(90,beob.minute));
  }
  const letzte = Math.max(0, ...(sp.tore || []).map(g => Number(g.minute) || 0));
  return Math.max(geschaetzteMinute(sp.anstoss), letzte);
}

function rangfolge(ordnung, pkt, tor, geg, ht, gt, paar, zufall) {
  const T = ordnung.length;
  const gleich = (a,b) => pkt[a] === pkt[b] && tor[a]-geg[a] === tor[b]-geg[b] && tor[a] === tor[b];
  ordnung.sort((a,b) => pkt[b]-pkt[a] || (tor[b]-geg[b])-(tor[a]-geg[a]) || tor[b]-tor[a]);
  for (let i=0; i<T;) {
    let j=i+1;
    while(j<T && gleich(ordnung[i], ordnung[j])) j++;
    if(j-i>1) {
      const gruppe=ordnung.slice(i,j);
      const komplett=gruppe.every(a=>gruppe.every(b=>a===b || paar[a*T+b]>0));
      const werte=new Map(gruppe.map(a=>{
        let diff=0, aus=0, gesamt=0;
        for(let b=0;b<T;b++) gesamt+=gt[b*T+a];
        for(const b of gruppe) if(a!==b) {
          diff+=ht[a*T+b]+gt[b*T+a]-gt[a*T+b]-ht[b*T+a];
          aus+=gt[b*T+a];
        }
        return [a,[komplett?diff:0, komplett?aus:0, komplett?gesamt:0, zufall?Math.random():-a]];
      }));
      gruppe.sort((a,b)=>{
        const x=werte.get(a),y=werte.get(b);
        return y[0]-x[0] || y[1]-x[1] || y[2]-x[2] || y[3]-x[3];
      });
      ordnung.splice(i,j-i,...gruppe);
    }
    i=j;
  }
  return ordnung;
}

function simuliere(d) {
  const ids = Object.keys(d.teams).map(Number);
  const idx = Object.fromEntries(ids.map((id, i) => [id, i]));
  const T = ids.length, N = LIVE_SIMULATIONEN;
  const pkt0 = new Float64Array(T), tor0 = new Float64Array(T), geg0 = new Float64Array(T);
  const ht0 = new Int16Array(T*T), gt0 = new Int16Array(T*T), paar = new Int16Array(T*T);
  // laufende Spiele NICHT als fertig zählen: Basis nur aus beendeten
  for (const s of d.spiele) {
    if (!s.beendet || !s.erg) continue;
    const h = idx[s.heim], g = idx[s.gast], [a, b] = s.erg;
    ht0[h*T+g] += a; gt0[h*T+g] += b; paar[h*T+g]++;
    tor0[h] += a; geg0[h] += b; tor0[g] += b; geg0[g] += a;
    if (a > b) pkt0[h] += 3; else if (a < b) pkt0[g] += 3; else { pkt0[h]++; pkt0[g]++; }
  }
  // Verteilungen der offenen Spiele vorbereiten (kumulativ)
  const offen = [];
  for (const s of d.spiele) {
    if (s.beendet) continue;
    if (!s.prognose) throw new Error("Fehlende Prognose für Spiel " + s.id);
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
    paar[idx[s.heim]*T+idx[s.gast]]++;
    offen.push({ h: idx[s.heim], g: idx[s.gast], k, kum, plusH, plusG });
  }
  const platzZaehler = ids.map(() => new Float64Array(T));
  const pktSumme = new Float64Array(T);
  const pkt = new Float64Array(T), tor = new Float64Array(T), geg = new Float64Array(T);
  const ordnung = ids.map((_, i) => i);
  const ht = new Int16Array(T*T), gt = new Int16Array(T*T);
  const aufZaehler = ids.map(() => new Float64Array(T));
  const gesperrt = new Set(d.nicht_aufstieg || []);
  const punkteVerteilung = ids.map(() => new Int32Array(3*d.spiele.length+1));
  for (let n = 0; n < N; n++) {
    pkt.set(pkt0); tor.set(tor0); geg.set(geg0); ht.set(ht0); gt.set(gt0);
    for (const o of offen) {
      const r = Math.random() * o.kum[o.kum.length - 1];
      let lo = 0, hi = o.kum.length - 1;
      while (lo < hi) { const mid = (lo + hi) >> 1; if (o.kum[mid] < r) lo = mid + 1; else hi = mid; }
      const a = Math.floor(lo / o.k) + o.plusH, b = (lo % o.k) + o.plusG;
      ht[o.h*T+o.g] += a; gt[o.h*T+o.g] += b;
      tor[o.h] += a; geg[o.h] += b; tor[o.g] += b; geg[o.g] += a;
      if (a > b) pkt[o.h] += 3; else if (a < b) pkt[o.g] += 3; else { pkt[o.h]++; pkt[o.g]++; }
    }
    rangfolge(ordnung,pkt,tor,geg,ht,gt,paar,true);
    let auf = 0;
    for (let r = 0; r < T; r++) {
      const i=ordnung[r];
      platzZaehler[i][r]++;
      if (!gesperrt.has(ids[i])) aufZaehler[i][auf++]++;
    }
    for (let i = 0; i < T; i++) { pktSumme[i] += pkt[i]; punkteVerteilung[i][pkt[i]]++; }
  }
  const erg = {};
  ids.forEach((id, i) => {
    const plaetze = Array.from(platzZaehler[i], (c) => c / N);
    const zonen = {};
    for (const [name, pl] of Object.entries(d.zonen)) zonen[name] = pl.reduce((s, p) => s + (d.liga === "bl3" && ["Aufstieg","Relegation"].includes(name) ? (aufZaehler[i][p-1] || 0)/N : (plaetze[p-1] || 0)), 0);
    function quantil(q) { let a=0; for(let j=0;j<punkteVerteilung[i].length;j++) { a+=punkteVerteilung[i][j]; if(a>=q*N) return j; } return null; }
    erg[id] = {
      punkte_schnitt: pktSumme[i] / N,
      platz_schnitt: plaetze.reduce((s, p, r) => s + p * (r + 1), 0),
      plaetze, zonen,
      punkte_p10: quantil(.1), punkte_p90: quantil(.9),
    };
  });
  return erg;
}

// Bedingte Resttorverteilung für frei gewählte Szenarien.
// Faktor 1 lässt die Ausgangsverteilung unverändert.
function liveSzenario(p, erg, minute, rest, rot, xg, tempo) {
  const dauer = minute + rest;
  const m = liveMatrix(p, erg, dauer ? 90*minute/dauer : 90);
  const faktoren = [p.lam,p.mu].map((rate,i)=>{
    const form = xg && rate>0 ? (rate+xg[i])/(rate*(1+minute/90)) : 1;
    return Math.max(.25, Math.min(3, form * .75**rot[i] * tempo[i]));
  });
  const result = [0,0,0];
  m.forEach((row,i)=>row.forEach((v,j)=>{
    result[tendenz(erg[0]+i,erg[1]+j)] += v*faktoren[0]**i*faktoren[1]**j;
  }));
  const summe = result.reduce((a,b)=>a+b);
  return result.map(v=>v/summe);
}
