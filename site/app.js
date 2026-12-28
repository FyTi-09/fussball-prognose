/* Fußball-Prognose – Oberfläche und Live-Teil.
 *
 * Die schweren Berechnungen macht Python (run.py) und legt sie in data/*.json ab.
 * Dieses Skript zeigt sie an und ergänzt während der Spiele den Live-Teil:
 * Es holt alle 60 Sekunden die Spielstände von OpenLigaDB und rechnet
 * Live-Siegchancen, Live-Tabelle und Live-Tabellenprognose direkt im Browser.
 */
"use strict";

const API = "https://api.openligadb.de";
const LIVE_INTERVALL = 60_000;

const QUELLE = "https://github.com/FyTi-09/fussball-prognose";   // für „Selbst nachprüfen“   // im Browser, jede Minute während der Spiele
let liveGeneration = 0;
let ligaGeneration = 0;
const ZUSTAND = {
  index: null, daten: {}, treffer: null, backtest: null,
  liga: null, ansicht: "spieltag", spielfilter: "alle", spielsuche: "", spieltag: {}, team: null,
  matchId: null, matchScroll: 0, tabellenmodus: "aktuell", filterOffen: false, bonusOffen: false,
  offen: new Set(), liveVerlauf: {}, liveTimer: null, liveSim: {}, liveStand: null,
};
const $ = (s, el = document) => el.querySelector(s);
const inhalt = $("#inhalt");

/* ---------- Hilfsfunktionen ---------- */
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const pct = (x, d = 0) => (x == null ? "–" : (x * 100).toFixed(d).replace(".", ",") + " %");
const zahl = (x, d = 1) => (x == null ? "–" : Number(x).toFixed(d).replace(".", ","));
const sicherUrl = (u) => (/^https?:\/\//i.test(u || "") ? u : "#");
const TAGE = ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"];
function datum(iso) {
  const d = new Date(iso);
  return `${TAGE[d.getDay()]} ${String(d.getDate()).padStart(2, "0")}.${String(d.getMonth() + 1).padStart(2, "0")}. ` +
    `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

const daten = () => ZUSTAND.daten[ZUSTAND.liga];
const team = (id) => daten().teams[id] || { name: "?", kurz: "?", logo: "" };
const logo = (t) => (t.logo ? `<img src="${esc(t.logo)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : "");

async function ladeJson(pfad) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15000);
  try {
    const r = await fetch(pfad, { cache: "no-cache", signal: controller.signal });
    if (!r.ok) throw new Error(pfad + ": " + r.status);
    return await r.json();
  } finally { clearTimeout(timer); }
}

/* ---------- Mathe: Ergebnis-Matrix wie in Python ---------- */





/* ---------- Live ---------- */

// Bedingte Endergebnisverteilung: beobachtete Tore als Binomial-Ausdünnung
// der vor Anpfiff marktangepassten Endergebnismatrix. Bei Minute 0 = Vorhersage.


function liveWahrscheinlichkeit(sp) {
  const p = sp.prognose;
  if (!p || !sp.erg) return null;
  const minute = liveMinute(sp);
  const m = liveMatrix(p, sp.erg, minute);
  const t = [0, 0, 0];
  m.forEach((z, i) => z.forEach((v, j) => { t[tendenz(sp.erg[0] + i, sp.erg[1] + j)] += v; }));
  const beob = frischerStand(sp);
  return { p:minute >= 90 ? null : t, minute, minutenquelle:beob ? "beobachtet" : "geschätzt", rot:beob?.rot };
}
function istLiveFenster(sp) {
  const start = new Date(sp.anstoss).getTime();
  return !sp.beendet && Date.now() >= start && Date.now() <= start + 150 * 60000;
}
function standAus(m) {
  const res = (m.matchResults || []).slice().sort((a, b) => a.resultOrderID - b.resultOrderID);
  const end = res.filter((r) => r.resultTypeID === 2);
  const r = end.length ? end[end.length - 1] : null;
  if (m.matchIsFinished && r) return [r.pointsTeam1, r.pointsTeam2];
  const tore = m.goals || [];
  if (tore.length) { const g = tore[tore.length - 1]; return [g.scoreTeam1 ?? 0, g.scoreTeam2 ?? 0]; }
  if (r) return [r.pointsTeam1, r.pointsTeam2];
  return Date.now() >= new Date(m.matchDateTimeUTC || m.matchDateTime).getTime() ? [0, 0] : null;
}

function simuliereAsynchron(d) {
  if (typeof Worker === "undefined") return Promise.resolve(simuliere(d));
  return new Promise((resolve, reject) => {
    let worker;
    try { worker = new Worker("live-worker.js"); } catch (e) { reject(e); return; }
    const timer = setTimeout(() => { worker.terminate(); reject(new Error("Live-Simulation: Zeitlimit")); }, 30000);
    function fertig() { clearTimeout(timer); worker.terminate(); }
    worker.onmessage = ({data}) => { fertig(); data.error ? reject(new Error(data.error)) : resolve(data.simulation); };
    worker.onerror = (e) => { fertig(); reject(e); };
    worker.postMessage(d);
  }).catch(() => simuliere(d));
}

async function liveAktualisieren() {
  const generation = ++liveGeneration;
  const d = daten();
  if (!d) return;
  const spieltage = new Set([d.aktueller_spieltag]);
  d.spiele.forEach((s) => { if (istLiveFenster(s)) spieltage.add(s.st); });
  let geaendert = false;
  for (const st of spieltage) {
    let liste;
    try { liste = await ladeJson(`${API}/getmatchdata/${d.liga}/${d.saison}/${st}`); } catch { continue; }
    if (generation !== liveGeneration || daten() !== d) return;
    for (const m of liste) {
      const sp = d.spiele.find((s) => s.id === m.matchID);
      if (!sp) continue;
      const erg = standAus(m);
      const beendet = !!m.matchIsFinished;
      const neueTore = (m.goals || []).map((g) => ({ minute: g.matchMinute, name: g.goalGetterName, heim: g.scoreTeam1, gast: g.scoreTeam2, elfmeter: g.isPenalty, eigentor: g.isOwnGoal }));
      if (JSON.stringify(erg) !== JSON.stringify(sp.erg) || beendet !== sp.beendet) geaendert = true;
      sp.erg = erg; sp.beendet = beendet; sp.tore = neueTore;
      sp.live = !beendet && erg != null && istLiveFenster(sp);
      if (sp.live) {
        const lw = liveWahrscheinlichkeit(sp);
        if (lw?.p) (ZUSTAND.liveVerlauf[sp.id] ||= []).push({ min: lw.minute, p: lw.p });
      }
    }
  }
  const nochLive = d.spiele.some((s) => s.live || istLiveFenster(s));
  if (geaendert || nochLive) {
    try {
      const simulation = await simuliereAsynchron(d);
      if (generation !== liveGeneration || daten() !== d) return;
      ZUSTAND.liveSim[d.liga] = simulation;
      ZUSTAND.liveStand = new Date();
    } catch (e) { console.warn('Live-Simulation vorübergehend nicht verfügbar', e); }
  }
  if (generation !== liveGeneration || daten() !== d) return;
  zeichne();
  clearTimeout(ZUSTAND.liveTimer);
  if (nochLive) ZUSTAND.liveTimer = setTimeout(liveAktualisieren, LIVE_INTERVALL);
  else {
    // nächste Prüfung kurz vor dem nächsten Anstoß
    const naechster = d.spiele.filter((s) => !s.beendet && new Date(s.anstoss) > Date.now())
      .map((s) => new Date(s.anstoss).getTime()).sort((a, b) => a - b)[0];
    if (naechster && naechster - Date.now() < 6 * 3600e3) {
      ZUSTAND.liveTimer = setTimeout(liveAktualisieren, Math.max(naechster - Date.now() + 60000, 30000));
    }
  }
}

/* Live-Tabelle (laufende Spiele zählen mit ihrem aktuellen Stand) */
function tabelleJetzt(d) {
  const t = {};
  Object.keys(d.teams).forEach((id) => { t[id] = { id: +id, sp: 0, s: 0, u: 0, n: 0, tore: 0, gegentore: 0, pkt: 0, live: false }; });
  for (const s of d.spiele) {
    if (!s.erg || !(s.beendet || s.live)) continue;
    const h = t[s.heim], g = t[s.gast], [a, b] = s.erg;
    if (!h || !g) continue;
    h.sp++; g.sp++; h.tore += a; h.gegentore += b; g.tore += b; g.gegentore += a;
    if (s.live) { h.live = g.live = true; }
    if (a > b) { h.s++; g.n++; h.pkt += 3; } else if (a < b) { g.s++; h.n++; g.pkt += 3; } else { h.u++; g.u++; h.pkt++; g.pkt++; }
  }
  const werte = Object.values(t), T = werte.length;
  const idx = Object.fromEntries(werte.map((z,i)=>[z.id,i]));
  const ht = new Int16Array(T*T), gt = new Int16Array(T*T), paar = new Int16Array(T*T);
  for(const s of d.spiele) if(s.beendet && s.erg && idx[s.heim] != null && idx[s.gast] != null) {
    const k=idx[s.heim]*T+idx[s.gast]; ht[k]+=s.erg[0]; gt[k]+=s.erg[1]; paar[k]++;
  }
  const liste = rangfolge(werte.map((_,i)=>i), werte.map(z=>z.pkt), werte.map(z=>z.tore), werte.map(z=>z.gegentore), ht,gt,paar,false).map(i=>werte[i]);
  liste.forEach((z, i) => { z.platz = i + 1; });
  return liste;
}

/* Live-Tabellenprognose: Restsaison im Browser simulieren */


/* ---------- Zeichnen ---------- */
function balken(p) {
  return `<div class="balken" role="img" aria-label="Heimsieg ${pct(p[0])}, Remis ${pct(p[1])}, Gastsieg ${pct(p[2])}">
    <div class="h" style="width:${p[0] * 100}%"></div><div class="x" style="width:${p[1] * 100}%"></div><div class="a" style="width:${p[2] * 100}%"></div></div>
    <div class="prozente"><span>${pct(p[0])}</span><span class="m">Remis ${pct(p[1])}</span><span>${pct(p[2])}</span></div>`;
}

function sparkline(verlauf) {
  if (!verlauf || verlauf.length < 2) return "";
  const W = 300, H = 46;
  const x = (m) => (m / 93) * W;
  const lin = (k) => verlauf.map((v, i) => `${i ? "L" : "M"}${x(v.min).toFixed(1)},${(H - v.p[k] * H).toFixed(1)}`).join("");
  return `<svg class="live-verlauf" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Verlauf der Siegchancen">
    <line x1="0" x2="${W}" y1="${H / 2}" y2="${H / 2}" stroke="var(--border)" stroke-width="1"/>
    <path d="${lin(0)}" fill="none" stroke="var(--heim)" stroke-width="2" vector-effect="non-scaling-stroke"/>
    <path d="${lin(2)}" fill="none" stroke="var(--gast)" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>`;
}

function kiBox(ki, sp) {
  if (!ki) return "";
  const infos = (ki.infos || []).map((i) => {
    const wer = i.team === "heim" ? team(sp.heim).kurz : i.team === "gast" ? team(sp.gast).kurz : "";
    const quellen = (i.quellen || []).map((q) => `<a class="quelle" href="${esc(sicherUrl(q.link))}" target="_blank" rel="noopener noreferrer nofollow" title="${esc(q.titel)}">${esc(q.quelle || "Quelle")}${q.datum ? " · "+esc(datum(q.datum)) : ""}</a>`).join(", ");
    return `<li>${wer ? `<b>${esc(wer)}:</b> ` : ""}${esc(i.text)} <span class="muted">(Schlagzeilen, Inhalt ungeprüft · ${quellen})</span></li>`;
  }).join("");
  return `<div class="ki-box"><h4>KI-Einschätzung <span class="badge">${esc(ki.anbieter || "KI")}</span></h4>
    ${ki.vorschau ? `<div>${esc(ki.vorschau)}</div>` : ""}
    ${ki.tipp ? `<div style="margin-top:6px">KI-Tipp: <b>${ki.tipp[0]}:${ki.tipp[1]}</b>${ki.p ? ` <span class="muted small">(${pct(ki.p[0])} / ${pct(ki.p[1])} / ${pct(ki.p[2])})</span>` : ""}</div>` : ""}
    ${infos ? `<ul>${infos}</ul>` : `<div class="muted small">Keine belegten Meldungen gefunden.</div>`}
    <div class="muted small" style="margin-top:4px">Automatisch erstellt, Stand ${esc(datum(ki.stand))}. Nur Aussagen mit Quelle werden angezeigt.</div></div>`;
}

/* ---------- Begründungen: warum dieser Tipp? ---------- */
const TENDENZ_NAME = (t, h, g) => [`Sieg ${h.kurz}`, "Remis", `Sieg ${g.kurz}`][t];
function prozentText(k) { return `${Math.abs(Math.round((k - 1) * 100))} %`; }

// Jeder Modellteil als Satz mit echter Kennzahl, dazu sein Beitrag (Prozentpunkte je Ausgang)
// Satz und Kurzform für einen Einfluss aus dem Rückwärtstest (Form, Elo, Heimstärke …)
function einflussText(art, sp, h, g) {
  const i = sp.info || {};
  const vz = (x) => (x > 0 ? "+" : x < 0 ? "−" : "±") + zahl(Math.abs(x), 1);
  const wer = (paar) => [h, g].filter((_, k) => paar?.[k]).map((t) => t.kurz).join(" und ");
  switch (art) {
    case "einfluss_form": {
      const besser = i.form_heim >= i.form_gast ? h : g;
      return { text: `Form (letzte 5): ${h.kurz} ${vz(i.form_heim)} Tore/Spiel, ${g.kurz} ${vz(i.form_gast)}`, kurz: `Form ${besser.kurz}` };
    }
    case "einfluss_elo": {
      const besser = i.elo_heim >= i.elo_gast ? h : g;
      return { text: `Elo-Stärke: ${h.kurz} ${i.elo_heim} gegen ${g.kurz} ${i.elo_gast}`, kurz: `Elo ${besser.kurz}` };
    }
    case "einfluss_heimstaerke":
      return { text: `${h.kurz} ist zu Hause ${i.heimstaerke >= 0 ? "stärker" : "schwächer"} als auswärts – mehr als bei anderen Teams üblich`,
        kurz: `Heimstärke ${h.kurz}` };
    case "einfluss_aufsteiger":
      return { text: `Aufsteiger-Schwung: ${wer(i.aufsteiger) || "Aufsteiger"} (wirkt in der Hinrunde)`, kurz: `Aufsteiger ${wer(i.aufsteiger)}` };
    case "einfluss_absteiger":
      return { text: `Nach dem Abstieg: ${wer(i.absteiger) || "Absteiger"} (wirkt in der Hinrunde)`, kurz: `Absteiger ${wer(i.absteiger)}` };
    case "einfluss_ruhetage":
      return { text: `Ruhetage: ${h.kurz} ${zahl(i.ruhe_heim, 0)}, ${g.kurz} ${zahl(i.ruhe_gast, 0)}`, kurz: "Ruhetage" };
    case "einfluss_nichts_eigen":
    case "einfluss_nichts_gegner": {
      const w = [[h, i.nichts_heim], [g, i.nichts_gast]].filter(([, f]) => f).map(([t]) => t.kurz).join(" und ");
      return { text: `${w || "Ein Team"} hat tabellarisch nichts mehr zu spielen`, kurz: "Motivation" };
    }
    case "einfluss_weitere":
      return { text: "Weitere kleine Einflüsse zusammen", kurz: "weitere Einflüsse" };
    default:
      return null;
  }
}

function gruendeListe(sp) {
  const p = sp.prognose, h = team(sp.heim), g = team(sp.gast), d = daten();
  if (!p?.warum) return [];
  const liste = p.warum.faktoren.map((f) => {
    const k = f.kennzahl, mehr = k >= 1;
    const text = {
      heimvorteil: `Heimvorteil: In der ${d.name} treffen Heimteams ${prozentText(k)} öfter`,
      angriff_heim: `${h.kurz} trifft ${prozentText(k)} ${mehr ? "mehr" : "weniger"} als der Liga-Schnitt`,
      abwehr_gast: `${g.kurz} kassiert ${prozentText(k)} ${mehr ? "mehr" : "weniger"} Gegentore als der Schnitt`,
      angriff_gast: `${g.kurz} trifft ${prozentText(k)} ${mehr ? "mehr" : "weniger"} als der Liga-Schnitt`,
      abwehr_heim: `${h.kurz} kassiert ${prozentText(k)} ${mehr ? "mehr" : "weniger"} Gegentore als der Schnitt`,
      spielplan: `Spielplan: ${(p.begruendung || []).filter((x) => !x.text.startsWith("Buchmacher")).map((x) => x.text).join(", ") || "Ruhetage und Motivation"}`,
    }[f.art] || f.art;
    const kurz = {
      heimvorteil: "Heimvorteil",
      angriff_heim: `${mehr ? "starker" : "schwacher"} Angriff ${h.kurz}`,
      abwehr_gast: `${mehr ? "anfällige" : "starke"} Abwehr ${g.kurz}`,
      angriff_gast: `${mehr ? "starker" : "schwacher"} Angriff ${g.kurz}`,
      abwehr_heim: `${mehr ? "anfällige" : "starke"} Abwehr ${h.kurz}`,
      spielplan: "Spielplan",
    }[f.art] || f.art;
    const ein = f.art.startsWith("einfluss_") ? einflussText(f.art, sp, h, g) : null;
    return { art: f.art, text: ein ? ein.text : text, kurz: ein ? ein.kurz : kurz, pp: f.pp };
  });
  if (p.p_markt && p.quoten_gewicht > 0) {
    liste.push({ art: "markt", kurz: "Buchmacherquoten",
      text: `Buchmacher sehen ${pct(p.p_markt[0])} / ${pct(p.p_markt[1])} / ${pct(p.p_markt[2])} (zu ${Math.round(p.quoten_gewicht * 100)} % eingerechnet)`,
      pp: [0, 1, 2].map((i) => Math.round((p.p[i] - p.p_modell[i]) * 1000) / 10) });
  }
  return liste;
}

// Wichtigste Gründe für die getippte Tendenz (kurz, für die Karte)
function hauptgrund(sp, bt) {
  const t = tendenz(bt.tipp[0], bt.tipp[1]);
  const liste = gruendeListe(sp).filter((x) => x.pp[t] > 0.5).sort((a, b) => b.pp[t] - a.pp[t]);
  if (!liste.length) return "";
  const ohneHeim = liste.filter((x) => x.art !== "heimvorteil");
  const wahl = (ohneHeim[0] && ohneHeim[0].pp[t] >= 3) ? ohneHeim.slice(0, 2) : liste.slice(0, 2);
  return `<div class="hauptgrund small">Grund: ${wahl.map((x) => `${esc(x.kurz)} <span class="pp plus">+${zahl(x.pp[t])}</span>`).join(" · ")}</div>`;
}

function warumBlock(sp, bt) {
  const p = sp.prognose, h = team(sp.heim), g = team(sp.gast), d = daten();
  const t = tendenz(bt.tipp[0], bt.tipp[1]);
  const liste = gruendeListe(sp);
  if (!liste.length) return "";
  const ziel = TENDENZ_NAME(t, h, g);
  const b = p.warum.basis;
  const zeilen = liste.slice().sort((x, y) => Math.abs(y.pp[t]) - Math.abs(x.pp[t])).map((x) => {
    const v = x.pp[t];
    const breite = Math.min(100, Math.abs(v) * 4);
    return `<div class="warum-zeile"><span>${esc(x.text)}</span>
      <span class="warum-balken"><i class="${v >= 0 ? "plus" : "minus"}" style="width:${breite}%"></i></span>
      <span class="pp ${v >= 0 ? "plus" : "minus"}">${v >= 0 ? "+" : "−"}${zahl(Math.abs(v))}</span></div>`;
  }).join("");
  return `<div><h4>Warum ${esc(ziel)}?</h4>
    <div class="small muted" style="margin-bottom:6px">Ausgangslage: zwei durchschnittliche Teams der ${esc(d.name)} auf neutralem Platz – Heim ${pct(b[0])} · Remis ${pct(b[1])} · Gast ${pct(b[2])}. So verändert jeder Punkt die Chance auf <b>${esc(ziel)}</b> (in Prozentpunkten):</div>
    ${zeilen}
    <div class="warum-ergebnis">Ergebnis: <b>${esc(ziel)} ${pct(bt.p[t])}</b>.</div></div>`;
}

/* Woher kommt der Tipp? Drei Schritte, für jedes Spiel gleich aufgebaut. */
function quelleMarke(bt) {
  const text = { Buchmacher: "aus Buchmacherquoten", Gemischt: "Modell + Quoten", Modell: "aus Rechenmodell" }[bt.quelle];
  const tip = bt.quelle === "Modell" ? "Für dieses Spiel gibt es noch keine Buchmacherquoten – der Tipp beruht nur auf dem Rechenmodell."
    : "Die Chancen kommen von den Buchmachern (im Rückwärtstest die meisten Punkte).";
  return `<span class="quelle-marke ${bt.quelle === "Modell" ? "modell" : "markt"}" data-tip="${esc(tip)}">${text}</span>`;
}
function entstehung(sp, bt) {
  const p = sp.prognose, r = ladeRegel(), h = team(sp.heim), g = team(sp.gast);
  const drei = (x) => `${pct(x[0])} / ${pct(x[1])} / ${pct(x[2])}`;
  const quellen = [
    ["Buchmacherquoten", p.p_markt, bt.quelle === "Buchmacher"],
    ["Rechenmodell", p.p_modell, bt.quelle === "Modell"],
    ...(bt.quelle === "Gemischt" ? [["Mischung", p.p, true]] : []),
    ["KI (nur zum Vergleich)", sp.ki?.p, false],
  ];
  const regelText = r.vorlage !== "eigen" && REGEL_VORLAGEN[r.vorlage] ? REGEL_VORLAGEN[r.vorlage].name : `eigene Regel (${r.exakt} / ${r.diff} / ${r.tendenz})`;
  const gewaehlt = (x) => x.tipp[0] === bt.tipp[0] && x.tipp[1] === bt.tipp[1];
  return `<div class="entstehung"><h4>So entsteht der Tipp ${bt.tipp[0]}:${bt.tipp[1]}</h4>
    <ol class="schritte">
      <li><div class="schritt-titel">Chancen ${esc(h.kurz)} / Remis / ${esc(g.kurz)}</div>
        ${quellen.map(([name, w, aktiv]) => `<div class="grund${aktiv ? " aktiv" : ""}"><span>${aktiv ? "✓ " : ""}${esc(name)}</span><span class="wert">${w ? drei(w) : '<span class="muted">noch keine</span>'}</span></div>`).join("")}
        <div class="small muted">✓ = verwendet. ${bt.quelle === "Modell" ? "Sobald Buchmacherquoten da sind, werden sie verwendet – im Rückwärtstest brachten sie rund 0,06 Punkte mehr pro Spiel." : "Buchmacherquoten brachten im Rückwärtstest die meisten Punkte."}</div></li>
      <li><div class="schritt-titel">Wahrscheinlichste Ergebnisse</div>
        <div class="chips">${bt.ergebnisse.map((x) => `<span class="chip">${x.e} · ${pct(x.p)}</span>`).join("")}</div>
        <div class="small muted">aus erwarteten Toren ${zahl(p.lam, 1)} : ${zahl(p.mu, 1)}, passend zu den verwendeten Chancen</div></li>
      <li><div class="schritt-titel">Tipp mit den meisten erwarteten Punkten (${esc(regelText)})</div>
        ${bt.rangliste.map((x) => `<div class="grund${gewaehlt(x) ? " aktiv" : ""}"><span>${gewaehlt(x) ? "✓ " : ""}${x.tipp[0]}:${x.tipp[1]}</span><span class="wert">Ø ${zahl(x.erw, 2)} Pkt.</span></div>`).join("")}
        <div class="small muted">Nicht immer das häufigste Ergebnis: Gezählt wird, wie viele Punkte ein Tipp im Schnitt über alle möglichen Ausgänge bringt. Die Regel stellst du im Tab Tippen ein.</div></li>
    </ol></div>`;
}

// Faktencheck: echte Zahlen dieser Saison (Einordnung; das Modell rechnet mit allen Spielen)
function einordnung(sp) {
  const d = daten(), h = team(sp.heim), g = team(sp.gast);
  const formHtml = (t) => {
    const f = (t.elo_verlauf || []).slice(-5);
    if (!f.length) return '<span class="muted">–</span>';
    const pkt = f.reduce((a, x) => a + (x.e === "S" ? 3 : x.e === "U" ? 1 : 0), 0);
    return `<span class="form">${f.map((x) => `<i class="f-${x.e}" data-tip="${x.heim ? "Heim" : "Auswärts"} ${esc(x.tore)} gegen ${esc(team(x.geg).kurz)}">${x.e}</i>`).join("")}</span> <span class="muted">${pkt} Pkt.</span>`;
  };
  const tab = (id) => (d.tabelle || []).find((z) => z.id === id);
  const bilanz = (id, heim) => {
    const liste = d.spiele.filter((x) => x.beendet && x.erg && (heim ? x.heim === id : x.gast === id));
    const r = [0, 0, 0]; let tore = 0, gegen = 0;
    liste.forEach((x) => { const [a, b] = heim ? x.erg : [x.erg[1], x.erg[0]]; tore += a; gegen += b; r[a > b ? 0 : a === b ? 1 : 2]++; });
    return liste.length ? `${r[0]}-${r[1]}-${r[2]} <span class="muted">(${tore}:${gegen})</span>` : '<span class="muted">–</span>';
  };
  const th = tab(sp.heim), tg = tab(sp.gast);
  const zeile = (name, a, b) => `<tr><td>${a}</td><th>${name}</th><td>${b}</td></tr>`;
  return `<div><h4>Faktencheck</h4><table class="fakten"><thead><tr><td><b>${esc(h.kurz)}</b></td><th></th><td><b>${esc(g.kurz)}</b></td></tr></thead><tbody>
    ${zeile("Tabelle", th ? `${th.platz}. · ${th.pkt} Pkt.` : "–", tg ? `${tg.platz}. · ${tg.pkt} Pkt.` : "–")}
    ${zeile("Form (5)", formHtml(h), formHtml(g))}
    ${zeile("Heim / Auswärts", bilanz(sp.heim, true), bilanz(sp.gast, false))}
    ${zeile("Elo", h.elo ?? "–", g.elo ?? "–")}
    ${sp.info ? zeile("Ruhetage", zahl(sp.info.ruhe_heim, 0), zahl(sp.info.ruhe_gast, 0)) : ""}
  </tbody></table><div class="small muted" style="margin-top:4px">Bilanz als Siege-Remis-Niederlagen, in Klammern Tore. Zur Einordnung: Das Modell bewertet die Stärke aus allen Spielen der letzten Jahre, neuere zählen mehr.</div></div>`;
}

function spielKarte(sp) {
  const h = team(sp.heim), g = team(sp.gast);
  const p = sp.prognose;
  const vorher = sp.prognose_vorher;
  const live = sp.live ? liveWahrscheinlichkeit(sp) : null;
  let badges = "";
  if (sp.live) badges += `<span class="badge live">Live ${frischerStand(sp) ? "" : "~"}${Math.round(live?.minute ?? 0)}'</span>`;
  else if (sp.beendet) badges += `<span class="badge">Beendet</span>`;
  if (sp.ki) badges += ` <span class="badge">KI</span>`;
  let mitte;
  if (sp.erg && (sp.beendet || sp.live)) mitte = `<div class="ergebnis">${sp.erg[0]}:${sp.erg[1]}</div>`;
  else if (p) mitte = `<div class="ergebnis muted">–:–</div>`;
  else mitte = `<div class="ergebnis muted">–:–</div>`;

  let unten = "";
  if (live) {
    const bt = besterTipp(sp, ladeRegel());
    unten += (live.p ? balken(live.p) : "<p>Abpfiff noch offen. Für die Nachspielzeit fehlt eine verlässliche Restzeit.</p>") + `<div class="tipp" style="margin-top:6px">Vor dem Spiel: Heimsieg ${pct(bt.p[0])} · Tipp <b>${bt.tipp[0]}:${bt.tipp[1]}</b></div>`;
  } else if (p && !sp.beendet) {
    const bt = besterTipp(sp, ladeRegel());
    unten += balken(bt.p) + `<div class="tipp" style="margin-top:6px">Tipp <b class="tipp-gross">${bt.tipp[0]}:${bt.tipp[1]}</b> ${quelleMarke(bt)}
      <span class="muted">· Ø ${zahl(bt.erw, 2)} Pkt.</span>${sp.ki?.tipp ? ` <span class="muted">· KI meint ${sp.ki.tipp[0]}:${sp.ki.tipp[1]}</span>` : ""}</div>` + hauptgrund(sp, bt);
  } else if (vorher && sp.erg) {
    const ep = vorher.tipprunde || vorher.kicktipp || vorher.endprognose;
    const treffer = (t) => {
      if (!t) return "";
      const ok = tendenz(t[0], t[1]) === tendenz(sp.erg[0], sp.erg[1]);
      const exakt = t[0] === sp.erg[0] && t[1] === sp.erg[1];
      return `<span class="badge ${ok ? "ok" : "falsch"}">${exakt ? "exakt ✓" : ok ? "Tendenz ✓" : "✗"}</span>`;
    };
    unten += (ep?.p ? balken(ep.p) : "") +
      `<div class="tipp" style="margin-top:6px">Prognose vorher: <b>${ep.tipp[0]}:${ep.tipp[1]}</b> ${treffer(ep.tipp)}` +
      (vorher.ki?.tipp ? ` · KI <b>${vorher.ki.tipp[0]}:${vorher.ki.tipp[1]}</b> ${treffer(vorher.ki.tipp)}` : "") + `</div>`;
  }

  // Details
  const teile = [];
  if (sp.aufstellung?.teams) {
    const a=sp.aufstellung;
    teile.push(`<div><h4>Aufstellung (API-Football)</h4><div class="small muted">Abgerufen ${esc(datum(a.stand))}; noch kein Einfluss auf die Modellprozente.</div><div class="zwei-spalten">${[ ['heim',h], ['gast',g] ].map(([rolle,t])=>{const x=a.teams[rolle];return x?`<div><b>${esc(t.kurz)} · ${esc(x.formation || '–')}</b><ol>${x.spieler.map(p=>`<li>${esc(p.name || '–')} · ${esc(p.position || '–')}</li>`).join('')}</ol></div>`:'';}).join('')}</div></div>`);
  }
  if(live)teile.push(`<div><h4>Live-Datenqualität</h4><p>Spielminute: ${Math.round(live.minute)} (${esc(live.minutenquelle)}). ${live.rot?`Gemeldete rote Karten: ${live.rot.heim} / ${live.rot.gast}.`:"Keine zeitlich passende Kartenmeldung."}</p><p class="small muted">Karten werden angezeigt, aber noch nicht als validierter Einfluss auf Resttore gerechnet. Spielzeit kann in der Nachspielzeit abweichen.</p>${liveVersuch(sp,live)}</div>`);
  if (live && ZUSTAND.liveVerlauf[sp.id]?.length > 1) {
    teile.push(`<div><h4>Verlauf der Siegchancen (seit Öffnen der Seite)</h4>${sparkline(ZUSTAND.liveVerlauf[sp.id])}</div>`);
  }
  if (sp.tore?.length) {
    teile.push(`<div><h4>Tore</h4><div class="tore-liste">${sp.tore.map((t) => `${t.minute ?? "?"}' ${esc(t.name || "?")} (${t.heim}:${t.gast})${t.elfmeter ? " Elfmeter" : ""}${t.eigentor ? " Eigentor" : ""}`).join(" · ")}</div></div>`);
  }
  if (p) {
    const markte = [["Über 2,5 Tore", p.ueber25], ["Beide treffen", p.beide_treffen],
      [`${h.kurz} zu Null`, p.zu_null?.[0]], [`${g.kurz} zu Null`, p.zu_null?.[1]]].filter(([, w]) => w != null);
    teile.push(`<div><h4>Tor-Wahrscheinlichkeiten</h4><div class="chips">${markte.map(([n, w]) => `<span class="chip">${esc(n)} · ${pct(w)}</span>`).join("")}</div></div>`);
    if (!sp.beendet) {
      const bt = besterTipp(sp, ladeRegel());
      const warum = warumBlock(sp, bt);
      // Herkunft des Tipps, Begründung und Faktencheck stehen ganz oben in den Details
      const mi=p.markt_info||{};
      const marktStand=mi.stand ? esc(datum(mi.stand))+" · "+esc(mi.quelle||"Quelle unbekannt")+(mi.cache_fallback?" · letzter gültiger Cache":"") : "Kein nachgewiesener Abrufzeitpunkt";
      teile.unshift(`<div><h4>Tippqualität & Alternativen</h4><p><b>${bt.tipp.join(":")}</b> · ${zahl(bt.erw,3)} erwartete Punkte · ${pct(bt.exaktChance,1)} exakte Trefferchance</p><p class="small muted">Punktedifferenz zur besten anderen Punkte-Alternative: ${zahl(bt.abstand,3)} erwartete Punkte. Keine Garantie.</p><div class="tabelle-wrap"><table class="t"><thead><tr><th>Tipp</th><th>Ø Punkte</th></tr></thead><tbody>${bt.rangliste.map(x=>`<tr><td>${x.tipp.join(":")}</td><td>${zahl(x.erw,3)}</td></tr>`).join("")}</tbody></table></div><p class="small">Quoten: ${marktStand}</p><p class="small muted">Die Prognoselabor-Modelle werden separat geprüft, nicht automatisch als Tipp übernommen.</p></div>`);
      const tm=p.tor_markt||{};
      if(tm.ueber25!=null||tm.handicap){teile.push(`<div><h4>Zusätzliche Marktinformationen</h4>${tm.ueber25!=null?`<p>Über 2,5 Tore: ${pct(tm.ueber25,1)}</p>`:""}${tm.handicap?`<p>Heim-Handicap ${zahl(tm.handicap.linie,2)} · normierter Marktanteil ${pct(tm.handicap.p_heim,1)}</p>`:""}<p class="small muted">${esc(tm.quelle||"Quelle unbekannt")} · ${tm.stand?esc(datum(tm.stand)):"Zeitpunkt unbekannt"}. Bei Ganz- und Viertellinien ist der Marktanteil keine einfache Siegchance. Nur experimentelle Modelle.</p></div>`);}
      const hi=p.labor?.hierarchie150_matrix_100?.info;
      if(hi){teile.push(`<div><h4>Hierarchisches Modell · Datenbasis</h4>${Object.entries(hi).map(([rolle,v])=>`<p><b>${esc(rolle==="heim"?h.kurz:g.kurz)}</b>: ${zahl(v.effektive_spiele,1)} zeitgewichtete Ligaspiele · Angriffsprior ${zahl(v.angriff_prior,3)} · Gegentorprior ${zahl(v.gegentor_prior,3)}</p>`).join("")}<p class="small muted">Liga- und gegnerbereinigte Stärken mit konservativem Transferprior. Werte nahe 1 entsprechen neutraler Vorinformation; effektive Spiele sind Gewichte, keine tatsächliche Spielanzahl. Experimentell.</p></div>`);}
      const lab=Object.entries(p.labor||{}).filter(([n,v])=>v?.tipp&&v?.p);
      if(lab.length){
        const gleich=lab.filter(([n,v])=>v.tipp.join(":")===bt.tipp.join(":")).length;
        const richtung=lab.filter(([n,v])=>tendenz(...v.tipp)===tendenz(...bt.tipp)).length;
        teile.unshift(`<div><h4>Modellübereinstimmung</h4><div class="audit-grid"><div><span class="small muted">Gleicher Ergebnistipp</span><strong>${gleich} / ${lab.length}</strong></div><div><span class="small muted">Gleiche Tendenz</span><strong>${richtung} / ${lab.length}</strong></div></div><p class="small muted">Verwandte Testvarianten sind nicht unabhängig. Übereinstimmung ist keine Trefferwahrscheinlichkeit und bewertet nicht deine persönliche Punkteregel.</p><div class="tabelle-wrap"><table class="t"><thead><tr><th>Testvariante (4/3/2)</th><th>Tipp</th><th>1 / X / 2</th></tr></thead><tbody>${lab.map(([n,v])=>`<tr><td>${esc(n)}</td><td>${v.tipp.join(":")}</td><td>${v.p.map(x=>pct(x)).join(" / ")}</td></tr>`).join("")}</tbody></table></div></div>`);
      }
      const personal=p.labor?.personal_v1;
      if(personal)teile.push(`<div><h4>Personaleinfluss (Testmodell)</h4><p>Tipp ${personal.tipp.join(":")} · Heim-Faktor ${zahl(personal.info.heim_faktor,3)} · Gast-Faktor ${zahl(personal.info.gast_faktor,3)}</p><p class="small muted">Regularisierte Zusammenhänge, nicht kausal. Kein produktiver Modellwechsel.</p></div>`);
      const av=p.aufstellungsvergleich||{};
      if(Object.keys(av).length)teile.push(`<div><h4>Startelf-Kontinuität</h4>${Object.entries(av).map(([rolle,v])=>`<p><b>${esc(rolle==="heim"?h.kurz:g.kurz)}</b>: ${v.gleiche} gleiche Spieler, ${v.wechsel} Wechsel gegenüber der letzten archivierten Startelf (${esc(datum(v.vergleich_anstoss))}). ${v.trainerwechsel===true?"Anderer Trainer beobachtet.":v.trainerwechsel===false?"Gleicher Trainer beobachtet.":""}</p>`).join("")}<p class="small muted">Beschreibender Vergleich, kein nachgewiesener Leistungs- oder Prognoseeinfluss.</p></div>`);
      teile.unshift(entstehung(sp, bt), warum || `<div><h4>Begründung</h4><div class="small">Reines Modell aus Angriffs- und Abwehrstärke, Heimvorteil und Liga-Niveau.</div></div>`, einordnung(sp));
    }
  }
  if (sp.h2h) {
    if (sp.h2h.length) {
      const bilanz = [0, 0, 0];   // Siege Heimteam dieses Spiels, Remis, Siege Gastteam
      sp.h2h.forEach((x) => {
        const [a, b] = x.heim === sp.heim ? x.erg : [x.erg[1], x.erg[0]];
        bilanz[tendenz(a, b)]++;
      });
      const zeilen = sp.h2h.map((x) => `<div class="grund small"><span>${esc(x.datum.split("-").reverse().join("."))}${x.pokal ? " · Pokal" : ""} · ${esc(team(x.heim).kurz)} – ${esc(team(x.gast).kurz)}</span><span class="wert"><b>${x.erg[0]}:${x.erg[1]}</b></span></div>`).join("");
      teile.push(`<div><h4>Direkter Vergleich (letzte ${sp.h2h.length})</h4><div class="small" style="margin-bottom:4px">${esc(h.kurz)} ${bilanz[0]} ${bilanz[0] === 1 ? "Sieg" : "Siege"} · ${bilanz[1]} Remis · ${esc(g.kurz)} ${bilanz[2]} ${bilanz[2] === 1 ? "Sieg" : "Siege"}</div>${zeilen}</div>`);
    } else {
      teile.push(`<div><h4>Direkter Vergleich</h4><div class="small muted">Keine Duelle in den letzten Jahren.</div></div>`);
    }
  }
  const ausf = [[h, sp.heim], [g, sp.gast]].filter(([t]) => t.ausfaelle?.length);
  if (ausf.length) {
    teile.push(`<div><h4>Ausfälle (API-Football)</h4>${ausf.map(([t]) => `<div><b>${esc(t.kurz)}:</b> ${t.ausfaelle.map((a) => `${esc(a.name)}${a.grund ? ` (${esc(a.grund)})` : ""}`).join(", ")}</div>`).join("")}</div>`);
  }
  teile.push(spielAnalyse(sp));
  if (sp.ki) teile.push(kiBox(sp.ki, sp));

  const offen = ZUSTAND.offen.has(sp.id) ? " open" : "";
  return `<article class="card spiel" data-id="${sp.id}">
    <div class="kopf"><span class="small muted">${datum(sp.anstoss)}</span><span>${badges}</span></div>
    <div class="paarung">
      <div class="team">${logo(h)}<span>${esc(h.kurz)}</span></div>
      <div class="mitte">${mitte}</div>
      <div class="team gast"><span>${esc(g.kurz)}</span>${logo(g)}</div>
    </div>
    ${unten}
    ${teile.length ? `<div class="score-detail-groups">${teile.map((teil,i)=>{const titel=teil.match(/<h4>(.*?)<\/h4>/s);return `<details class="score-detail-group" data-detail="${i}" ${ZUSTAND.detailOffen?.has(i)?"open":""}><summary>${titel?titel[1]:"Weitere Informationen"}</summary><div class="mehr-inhalt">${titel?teil.replace(titel[0],""):teil}</div></details>`;}).join("")}</div>` : ""}
  </article>`;
}

/* Auffällige Spiele eines Spieltags (nur noch nicht beendete mit Prognose) */
function highlights(spiele) {
  const offen = spiele.filter((s) => s.prognose && !s.beendet);
  if (offen.length < 3) return "";
  const name = (s) => `${team(s.heim).kurz} – ${team(s.gast).kurz}`;
  // Spitzenspiel = beide Teams stark: das Spiel, dessen schwächeres Team am stärksten ist
  const eloH = (s) => team(s.heim).elo || 0, eloG = (s) => team(s.gast).elo || 0;
  const elo = (s) => Math.min(eloH(s), eloG(s)) + (eloH(s) + eloG(s)) / 1e6;
  const favorit = (s) => Math.max(s.prognose.p[0], s.prognose.p[2]);
  const karten = [];
  const top = offen.reduce((a, b) => (elo(b) > elo(a) ? b : a));
  karten.push(["Spitzenspiel", name(top), `Elo ${Math.round(eloH(top))} gegen ${Math.round(eloG(top))}`, top.id]);
  const klar = offen.reduce((a, b) => (favorit(b) > favorit(a) ? b : a));
  const klarHeim = klar.prognose.p[0] >= klar.prognose.p[2];
  karten.push(["Klarster Favorit", team(klarHeim ? klar.heim : klar.gast).kurz, `${pct(favorit(klar))} Siegchance gegen ${team(klarHeim ? klar.gast : klar.heim).kurz}`, klar.id]);
  const knapp = offen.reduce((a, b) => (favorit(b) < favorit(a) ? b : a));
  karten.push(["Offenstes Spiel", name(knapp), `${pct(knapp.prognose.p[0])} / ${pct(knapp.prognose.p[1])} / ${pct(knapp.prognose.p[2])}`, knapp.id]);
  const mitMarkt = offen.filter((s) => s.prognose.p_markt);
  if (mitMarkt.length) {
    const abw = (s) => Math.max(...[0, 1, 2].map((k) => Math.abs(s.prognose.p_modell[k] - s.prognose.p_markt[k])));
    const x = mitMarkt.reduce((a, b) => (abw(b) > abw(a) ? b : a));
    if (abw(x) >= 0.05) {
      const k = [0, 1, 2].reduce((a, b) => (Math.abs(x.prognose.p_modell[b] - x.prognose.p_markt[b]) > Math.abs(x.prognose.p_modell[a] - x.prognose.p_markt[a]) ? b : a));
      const was = ["Heimsieg", "Remis", "Gastsieg"][k];
      karten.push(["Modell gegen Buchmacher", name(x), `${was}: Modell ${pct(x.prognose.p_modell[k])}, Buchmacher ${pct(x.prognose.p_markt[k])}`, x.id]);
    }
  }
  return `<div class="highlights">${karten.map(([t, n, z, id]) => `<button class="card highlight" data-spring="${id}"><div class="label">${esc(t)}</div><div class="name">${esc(n)}</div><div class="small muted">${esc(z)}</div></button>`).join("")}</div>`;
}

const ANSICHTEN = {spieltag:"Spiele", match:"Spielanalyse", tipprunde:"Tippcenter", tabelle:"Tabelle", analyse:"Analyse", teams:"Mannschaften", statistik:"Ligastatistik", treffer:"Prognosequalität"};
function zeigeAnsicht(ansicht, oben = true) {
  if (!Object.hasOwn(ANSICHTEN, ansicht)) return;
  ZUSTAND.ansicht = ansicht;
  if(ansicht !== "match") ZUSTAND.matchId = null;
  speichereWahl(); zeichne();
  if (oben) scrollTo({top:0});
}

function uebersichtAuswahl(spiele, nun) {
  const live = spiele.filter(s => s.live && !s.beendet);
  const offen = spiele.filter(s => !s.beendet && !s.live && new Date(s.anstoss).getTime() >= nun)
    .sort((a,b) => a.anstoss.localeCompare(b.anstoss) || a.id-b.id);
  return {live, offen};
}

function fehlerHtml(d){
  const f=ZUSTAND.treffer?.fehleranalyse?.[d.liga];
  if(!f?.n)return '<p class="small muted">Noch keine auswertbaren Vorabtipps.</p>';
  const labels={0:"Falsche Tendenz",2:"Nur Tendenz",3:"Tordifferenz",4:"Exakt"};
  const qlabels={markt_belegt:"Markt mit Abrufzeit",markt_ohne_nachweis:"Markt ohne belegte Abrufzeit",ohne_markt:"Ohne Markt"};
  const ep=f.erwartete_punkte;
  return `<div class="card audit-panel"><p class="small muted">${f.n} echte Standardtipps (4/3/2), keine nachträgliche Rekonstruktion.</p><div class="diag-punkte">${[0,2,3,4].map(k=>`<div><span>${labels[k]}</span><b>${f.punkteverteilung[k]}</b><span>${pct(f.punkteverteilung[k]/f.n,1)}</span><i style="width:${100*f.punkteverteilung[k]/f.n}%"></i></div>`).join("")}</div>
  <h4>Entwicklung</h4><div class="audit-grid">${[["Letzte 30",f.letzte_30],["30 davor",f.davor_30]].map(([n,v])=>`<div><span class="small muted">${n} (${v.n})</span><strong>${zahl(v.punkte_schnitt,3)}</strong><span>Ø Punkte</span></div>`).join("")}</div>
  <p class="small">${ep?.n?`Auf ${ep.n} Spielen: ${zahl(ep.erwartet,3)} erwartete vs. ${zahl(ep.real,3)} tatsächliche Punkte.`:"Erwartete Punkte sind für ältere Archive nicht gespeichert."}</p>
  <details><summary>Kalibrierung des empfohlenen Tipps</summary><p class="small muted">Vorhergesagte Tendenzchance gegenüber tatsächlich beobachteter Häufigkeit; kleine Stichproben sind nicht belastbar.</p><div class="tabelle-wrap"><table class="t"><thead><tr><th>Chance</th><th>n</th><th>Prognose</th><th>Real</th></tr></thead><tbody>${f.kalibrierung_tipp.map(v=>`<tr><td>${pct(v.von)}–${pct(v.bis)}</td><td>${v.n}</td><td>${pct(v.prognose,1)}</td><td>${pct(v.real,1)}</td></tr>`).join("")}</tbody></table></div><h4>Exakte Ergebnisse</h4><div class="tabelle-wrap"><table class="t"><thead><tr><th>Chance</th><th>n</th><th>Prognose</th><th>Real</th></tr></thead><tbody>${f.kalibrierung_exakt.map(v=>`<tr><td>${pct(v.von)}–${pct(v.bis)}</td><td>${v.n}</td><td>${pct(v.prognose,1)}</td><td>${pct(v.real,1)}</td></tr>`).join("")||'<tr><td colspan="4">Noch keine Daten</td></tr>'}</tbody></table></div></details>
  <details><summary>Fehlertypen & Datenquellen</summary><p class="small muted">Unterschiedliche Spielmengen; kein kausaler Nachweis für Quotenwirkung.</p><div class="tabelle-wrap"><table class="t"><thead><tr><th>Tipp → Ergebnis</th><th>1</th><th>X</th><th>2</th></tr></thead><tbody>${f.tendenzmatrix.map((r,i)=>`<tr><td>${["1","X","2"][i]}</td>${r.map(n=>`<td>${n}</td>`).join("")}</tr>`).join("")}</tbody></table></div>${Object.entries(f.quellengruppen).map(([k,v])=>`<p>${esc(qlabels[k]||k)}: ${v.n} Spiele · ${zahl(v.punkte_schnitt,3)} Ø Punkte</p>`).join("")}</details>
  <details><summary>Größte Überraschungen</summary><p class="small muted">Fehlprognosen nach vorheriger Tendenzchance sortiert; kein Beleg für einzelne Ursachen.</p>${f.ueberraschungen.map(v=>`<p><b>${esc(team(v.heim)?.kurz||String(v.heim))} – ${esc(team(v.gast)?.kurz||String(v.gast))}</b> · Tipp ${v.tipp.join(":")} · Ergebnis ${v.ergebnis.join(":")} · ${pct(v.chance)} Tendenzchance</p>`).join("")||"<p>Keine auswertbaren Überraschungen.</p>"}</details></div>`;
}

function laborHtml(d) {
  const tq=ZUSTAND.treffer, q=tq?.datenstatus?.[d.liga], l=tq?.labor?.[d.liga]||{}, st=tq?.tipp_stichtage?.[d.liga];
  const phase=ZUSTAND.backtest?.marktphasen?.[d.liga];
  const adaptiv=tq?.adaptiv?.[d.liga];
  const personal=tq?.personal, ml=ZUSTAND.backtest?.weitere_ml, freigabe=tq?.freigabe?.[d.liga];
  const wahl=ZUSTAND.backtest?.tippwahl?.[d.liga];
  const zeilen=Object.entries(l).sort((a,b)=>b[1].n-a[1].n||((b[1].delta_punkte||0)-(a[1].delta_punkte||0)));
  const namen={168:"7 Tage",72:"72 Std.",48:"48 Std.",24:"24 Std.",6:"6 Std.",1:"1 Std."};
  return `<div class="card audit-panel"><h4>Datenabdeckung · kommende Spiele</h4>${q?`<div class="audit-grid">${[["Marktquoten",q.markt],["Quoten mit Abrufzeit",q.markt_mit_abrufzeit],["Torquoten (Über/Unter 2,5)",q.tor_markt??0],["Handicap-Quoten",q.handicap??0],["Startelf vor Anpfiff",q.aufstellung_vor_anpfiff],["KI-Analyse",q.ki_vor_anpfiff]].map(([n,v])=>`<div><span class="small muted">${n}</span><strong>${v} / ${q.offen}</strong></div>`).join("")}</div>`:"<p>Noch keine aktuellen Qualitätsdaten.</p>"}<p class="small muted">Aufstellungen und KI sind erst kurz vor Spielbeginn zu erwarten; fehlende Werte werden nicht erfunden.</p>
  ${pruefstand(q,ZUSTAND.backtest,d.liga)}
  ${marktZeiten(st?.marktvergleich)}
  ${chancenLabor(ZUSTAND.backtest?.chancen_test?.[d.liga])}
  <h4>Gespeicherte Kicktipp-Stichtage</h4>${st?`<div class="tabelle-wrap"><table class="t"><thead><tr><th>Zeitpunkt</th><th>Spiele</th><th>Ø Punkte</th></tr></thead><tbody>${Object.entries(namen).sort((a,b)=>+b[0]-+a[0]).map(([h,n])=>`<tr><td>${n}</td><td>${st.fenster[h]?.n||0} / ${st.n}</td><td>${zahl(st.fenster[h]?.punkte_schnitt,3)}</td></tr>`).join("")}</tbody></table></div><p class="small">72/24h auf denselben Spielen: ${st.n_paare_72_24} Paare.</p>`:"<p>Keine Stichtagsdaten.</p>"}
  <details><summary>Modellfreigabe · unabhängige Folgeprüfung</summary><p class="small muted">Vorab festgelegter adaptiver Kandidat, zwei zeitlich getrennte Phasen, jeweils mindestens 150 Spiele und 20 Wochen, positiver Punktevorteil mit konservativer Wochen-Untergrenze. Kein automatischer Wechsel.</p>${freigabe?`<p><b>${esc(freigabe.status)}</b></p><p>Phasengrenze: ${esc(datum(freigabe.grenze))}</p><div class="tabelle-wrap"><table class="t"><thead><tr><th>Phase</th><th>n</th><th>Wochen</th><th>Δ Punkte</th><th>Untergrenze</th></tr></thead><tbody>${[freigabe.phase1,freigabe.phase2].map((v,i)=>`<tr><td>${i+1}</td><td>${v.n}</td><td>${v.wochen}</td><td>${zahl(v.delta,3)}</td><td>${zahl(v.untergrenze,3)}</td></tr>`).join("")}</tbody></table></div>`:"<p>Noch kein Freigabebericht.</p>"}</details>
  <details><summary>Spieler, Trainer und weitere KI-Modelle</summary><p class="small muted">Personalmodell: nur vor Anpfiff beobachtete Startelf und archivierte Basisraten, mindestens 200 Spiele. Keine kausale Spielerbewertung.</p><p>${personal?esc(personal.status)+" · "+personal.n+" Spiele · "+personal.merkmale+" Merkmale":"Noch kein Lernstand"}</p>${ml?Object.entries(ml.status).map(([k,v])=>`<p><b>${esc(k)}</b>: ${esc(v)}${ml.modelle[k]?.[d.liga]?" · "+zahl(ml.modelle[k][d.liga].punkte_schnitt,3)+" Ø Punkte (marktfreier historischer Test)":""}</p>`).join(""):"<p>Noch kein neuer ML-Vergleich.</p>"}</details>
  <details><summary>Adaptive Modellgewichtung</summary><p class="small muted">Lernt nur aus abgeschlossenen Spielen mit identischem Kandidatensatz, je Liga und Marktverfügbarkeit. Mindestens 50 echte Vergleichsspiele; der Standard behält mindestens 50 % Gewicht. Keine automatische Produktivfreigabe.</p>${adaptiv?Object.entries(adaptiv).map(([k,v])=>`<h4>${k==="mit_markt"?"Mit Markt":"Ohne Markt"}</h4><p>${v.n} gemeinsame Spiele · ${zahl(v.effektive_spiele,1)} zeitgewichtete Spiele · ${v.status==="experimentell"?"Testbetrieb":"Noch nicht genügend Daten"}</p><div class="tabelle-wrap"><table class="t"><thead><tr><th>Modell</th><th>Gewicht</th></tr></thead><tbody>${Object.entries(v.gewichte).map(([n,w])=>`<tr><td>${esc(n)}</td><td>${pct(w,1)}</td></tr>`).join("")}</tbody></table></div>`).join(""):"<p>Noch kein Lernstand veröffentlicht.</p>"}</details>
  <details><summary>Punkteoptimierung je Liga</summary><p class="small muted">Kandidatenwahl ausschließlich anhand früherer Optimierungssaisons. Die spätere Testsaison wurde bereits historisch betrachtet; für eine produktive Freigabe ist ein neuer prospektiver Vergleich erforderlich.</p>${wahl?`<p><b>Ausgewählter Testkandidat:</b> ${esc(wahl.auswahl==="standard"?"Standard beibehalten":wahl.auswahl)}</p><div class="tabelle-wrap"><table class="t"><thead><tr><th>Variante</th><th>Optimierung Δ</th><th>Test Δ</th><th>Testspiele</th></tr></thead><tbody>${Object.entries(wahl.varianten).sort((a,b)=>(b[1].optimierung.delta??-99)-(a[1].optimierung.delta??-99)).map(([n,v])=>`<tr><td>${esc(n)}</td><td>${zahl(v.optimierung.delta,3)}</td><td>${zahl(v.test.delta,3)}</td><td>${v.test.n}</td></tr>`).join("")}</tbody></table></div>`:"<p>Noch kein aktualisierter Rückwärtstest verfügbar.</p>"}</details>
  <details><summary>Historischer Quoten- und Torvergleich</summary><p class="small muted">Retrospektive CSV-Marktphasen, keine belegten 72-/24-Stunden-Quoten. Jede Vergleichsgruppe verwendet dieselben Spiele.</p>${phase?`<div class="tabelle-wrap"><table class="t"><thead><tr><th>Variante</th><th>n</th><th>Ø Punkte</th></tr></thead><tbody>${[["Frühere Quoten",phase.frueher],["Schlussquoten",phase.schluss],["Nur 1X2",phase["1x2_basis"]],["1X2 + Torquoten",phase["1x2_und_ueber25"]]].map(([n,k])=>`<tr><td>${n}</td><td>${k?.n||0}</td><td>${zahl(k?.punkte_schnitt,3)}</td></tr>`).join("")}</tbody></table></div>`:"<p>Noch kein neuer Rückwärtstest mit Marktphasen abgeschlossen.</p>"}</details>
  <details><summary>Experimentelle Modellvergleiche (${zeilen.length})</summary><p class="small muted">Identische Spiele, Standardregel 4/3/2. Kein Modellwechsel ohne unabhängige Folgeprüfung. Ab 300 Spielen beginnt eine belastbarere Prüfung; Intervalle sind deskriptiv.</p>${zeilen.length?`<div class="tabelle-wrap"><table class="t"><thead><tr><th>Variante</th><th>n</th><th>Δ Punkte</th><th>95%-Intervall</th></tr></thead><tbody>${zeilen.map(([n,v])=>`<tr><td>${esc(n)}</td><td>${v.n}</td><td>${zahl(v.delta_punkte,3)}</td><td>${v.intervall95_deskriptiv?.map(x=>zahl(x,3)).join(" bis ")||"–"}</td></tr>`).join("")}</tbody></table></div>`:"<p>Die ersten echten Testspiele fehlen noch.</p>"}</details></div>`;
}

function zeichneAnalyse() {
  const d=daten(), q=ZUSTAND.treffer?.je_liga?.[d.liga];
  const k=q?.tipprunde?.n ? q.tipprunde : q?.kicktipp?.n ? q.kicktipp : null;
  inhalt.innerHTML=`
    <section class="score-summary"><span>ECHTE PROGNOSEN · ${k ? k.n+" Spiele" : "Noch keine Auswertung"}</span><div><strong>${k ? pct(k.tendenz,1):"–"}</strong><span>richtige Tendenz</span></div><p>Vor Anpfiff gespeicherte Tipps, getrennt vom historischen Rückwärtstest.</p></section>
    <section class="score-section"><h2>Auswertung öffnen</h2><div class="score-menu">
      ${[["treffer","01","Prognosequalität","Trefferquote, Modellvergleich und 72-/24-Stunden-Stände"],["teams","02","Mannschaften","Form, Stärke und Elo-Verlauf je Verein"],["statistik","03","Ligastatistik","Tore, Serien und Saisonvergleich"]].map(([a,n,t,z])=>`<button data-ansicht="${a}"><span class="score-menu-num">${n}</span><span><b>${t}</b><small>${z}</small></span><span aria-hidden="true">›</span></button>`).join("")}</div></section>
    <section class="score-section"><h2>Fehleranalyse</h2>${fehlerHtml(d)}</section>
    <section class="score-section"><h2>Prognoselabor & Datenqualität</h2>${laborHtml(d)}</section>
    <p class="score-note">Alle Berechnungen und Quellen bleiben nachvollziehbar. Historische Testergebnisse sind keine Garantie für künftige Treffer.</p>`;
  inhalt.querySelectorAll("[data-ansicht]").forEach(b=>b.addEventListener("click",()=>zeigeAnsicht(b.dataset.ansicht)));
}

function spielStatus(s) { return s.beendet ? "beendet" : s.live ? "live" : "offen"; }
function passtSpiel(filter, suche, status, namen) {
  return (filter === "alle" || status === filter) && namen.toLocaleLowerCase("de").includes(suche.trim().toLocaleLowerCase("de"));
}

function spielKurz(sp, nun, berechne, liveBerechne) {
  if (sp.beendet) {
    const v=sp.prognose_vorher;
    const alt=v?.tipprunde || v?.kicktipp || v?.endprognose;
    return {status:"Abpfiff", wert:sp.erg?.join(":") || "–", label:"Ergebnis", p:null, tipp:alt?.tipp?.join(":") || null};
  }
  if (sp.live) {
    const l=liveBerechne(sp);
    return {status:"Live", wert:sp.erg?.join(":") || "–", label:"Spielstand", p:l?.p || null, tipp:null};
  }
  if (new Date(sp.anstoss).getTime() <= nun) return {status:"Status offen", wert:"–", label:"Ergebnis", p:null, tipp:null};
  const b=sp.prognose ? berechne(sp) : null;
  return {status:"", wert:b?.tipp?.join(":") || "–", label:"Tipp", p:b?.p || null, tipp:null};
}

function spielZeile(sp) {
  const h=team(sp.heim), g=team(sp.gast);
  const x=spielKurz(sp,Date.now(),s=>besterTipp(s,ladeRegel()),liveWahrscheinlichkeit);
  const zeit=new Date(sp.anstoss).toLocaleTimeString("de-DE",{hour:"2-digit",minute:"2-digit"});
  const p=x.p;
  return `<button class="score-match" data-match="${sp.id}" aria-label="${esc(h.name+" gegen "+g.name+", "+x.label+" "+x.wert+", Spielanalyse öffnen")}">
    <span class="score-match-time"><span class="${sp.live&&!sp.beendet?"score-live":""}">${esc(x.status||zeit)}</span>${x.status?`<small>${esc(zeit)}</small>`:""}</span>
    <span class="score-match-teams"><span>${logo(h)}<span>${esc(h.kurz||h.name)}</span></span><span>${logo(g)}<span>${esc(g.kurz||g.name)}</span></span></span>
    <span class="score-match-result"><small>${x.label}</small><strong>${esc(x.wert)}</strong>${x.tipp?`<small>Vorab: ${esc(x.tipp)}</small>`:""}</span>
    ${p?`<span class="score-odds" aria-label="Heimsieg ${pct(p[0])}, Remis ${pct(p[1])}, Auswärtssieg ${pct(p[2])}">${p.map((w,i)=>`<span class="${w===Math.max(...p)?"fav":""}"><small>${["1","X","2"][i]}</small><b>${pct(w)}</b></span>`).join("")}</span>`:""}
    <span class="score-chevron" aria-hidden="true">›</span></button>`;
}

function zeichneSpieltag() {
  const d=daten(), st=ZUSTAND.spieltag[d.liga]??d.aktueller_spieltag;
  const spiele=d.spiele.filter(s=>s.st===st).sort((a,b)=>a.anstoss.localeCompare(b.anstoss)||a.id-b.id);
  const gruppen=new Map();
  spiele.forEach(s=>{const tag=new Date(s.anstoss).toLocaleDateString("de-DE",{weekday:"long",day:"numeric",month:"long"});if(!gruppen.has(tag))gruppen.set(tag,[]);gruppen.get(tag).push(s);});
  const filter=[["alle","Alle"],["offen","Ausstehend"],["live","Live"],["beendet","Beendet"]];
  const nLive=spiele.filter(s=>spielStatus(s)==="live").length;
  const nFertig=spiele.filter(s=>s.beendet).length;
  inhalt.innerHTML=`
    <section class="score-round"><button data-st="${st-1}" ${st<=1?"disabled":""} aria-label="Vorheriger Spieltag">‹</button><div><label for="runde">SPIELTAG</label><select id="runde">${Array.from({length:d.spieltage},(_,i)=>`<option value="${i+1}" ${i+1===st?"selected":""}>${i+1}. Spieltag${i+1===d.aktueller_spieltag?" · aktuell":""}</option>`).join("")}</select><small>${nFertig} von ${spiele.length} beendet${nLive?` · ${nLive} live`:""}</small></div><button data-st="${st+1}" ${st>=d.spieltage?"disabled":""} aria-label="Nächster Spieltag">›</button></section>
    <div class="score-filterbar"><div class="score-segments" aria-label="Spielstatus">${filter.map(([v,n])=>`<button data-filter="${v}" aria-pressed="${v===ZUSTAND.spielfilter}">${n}</button>`).join("")}</div><button id="spiel-filter-toggle" class="score-search-button" aria-expanded="${ZUSTAND.filterOffen}" aria-controls="spiel-filter-panel" aria-label="Verein suchen">Suche</button></div>
    <div id="spiel-filter-panel" class="score-search-panel" ${ZUSTAND.filterOffen?"":"hidden"}><label for="spiel-suche">Vereinsname</label><input id="spiel-suche" type="search" placeholder="Verein eingeben" value="${esc(ZUSTAND.spielsuche)}"><button id="suche-reset">Löschen</button></div>
    <div class="score-list-caption"><span id="spiel-anzahl" role="status"></span><span>1 Heim · X Remis · 2 Gast</span></div>
    <div class="score-feed">${[...gruppen].map(([tag,liste])=>`<section class="score-day"><h2>${esc(tag)}</h2><div class="score-day-list">${liste.map(spielZeile).join("")}</div></section>`).join("")}</div>
    <div class="score-empty" id="spiel-leer" hidden>Keine passenden Spiele.</div>
    <details class="score-highlights"><summary>Spieltag-Highlights</summary>${highlights(spiele)||'<p class="small muted">Keine Highlights verfügbar.</p>'}</details>`;
  const suche=$("#spiel-suche");
  const anwenden=()=>{
    ZUSTAND.spielsuche=suche.value;let n=0;
    inhalt.querySelectorAll(".score-match").forEach(k=>{const s=spiele.find(s=>s.id===+k.dataset.match);if(!s)return;const h=team(s.heim),g=team(s.gast);k.hidden=!passtSpiel(ZUSTAND.spielfilter,suche.value,spielStatus(s),[h.name,h.kurz,g.name,g.kurz].join(" "));if(!k.hidden)n++;});
    inhalt.querySelectorAll(".score-day").forEach(g=>g.hidden=!g.querySelector(".score-match:not([hidden])"));
    $("#spiel-anzahl").textContent=`${n} von ${spiele.length} Spielen`;$("#spiel-leer").hidden=n>0;
    inhalt.querySelectorAll("[data-filter]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.filter===ZUSTAND.spielfilter)));
  };
  suche.addEventListener("input",anwenden);$("#suche-reset").addEventListener("click",()=>{suche.value="";anwenden();suche.focus();});
  $("#spiel-filter-toggle").addEventListener("click",()=>{ZUSTAND.filterOffen=!ZUSTAND.filterOffen;$("#spiel-filter-panel").hidden=!ZUSTAND.filterOffen;$("#spiel-filter-toggle").setAttribute("aria-expanded",String(ZUSTAND.filterOffen));if(ZUSTAND.filterOffen)suche.focus();else{suche.value="";anwenden();}});
  inhalt.querySelectorAll("[data-filter]").forEach(b=>b.addEventListener("click",()=>{ZUSTAND.spielfilter=b.dataset.filter;anwenden();}));
  $("#runde").addEventListener("change",e=>{ZUSTAND.spieltag[d.liga]=+e.target.value;zeichne();});
  inhalt.querySelectorAll("[data-st]").forEach(b=>b.addEventListener("click",()=>{ZUSTAND.spieltag[d.liga]=+b.dataset.st;zeichne();}));
  inhalt.querySelectorAll("[data-match],[data-spring]").forEach(b=>b.addEventListener("click",()=>{ZUSTAND.matchScroll=scrollY;ZUSTAND.detailOffen=new Set();ZUSTAND.matchId=+(b.dataset.match||b.dataset.spring);zeigeAnsicht("match");$("#match-zurueck")?.focus({preventScroll:true});}));
  anwenden();
}

function zeichneMatch() {
  const s=daten().spiele.find(s=>s.id===ZUSTAND.matchId);
  if(!s){zeigeAnsicht("spieltag");return;}
  const h=team(s.heim),g=team(s.gast);
  ZUSTAND.offen.add(s.id);
  inhalt.innerHTML=`<button class="score-back" id="match-zurueck">‹ Alle Spiele</button><div class="score-detail-caption">${esc(h.name)} – ${esc(g.name)}</div><div class="score-detail">${spielKarte(s)}</div>`;
  inhalt.querySelectorAll("[data-detail]").forEach(el=>el.addEventListener("toggle",()=>{if(!el.isConnected)return;ZUSTAND.detailOffen ||= new Set();el.open?ZUSTAND.detailOffen.add(+el.dataset.detail):ZUSTAND.detailOffen.delete(+el.dataset.detail);}));
  $("#match-zurueck").addEventListener("click",()=>{const id=ZUSTAND.matchId,y=ZUSTAND.matchScroll;zeigeAnsicht("spieltag",false);scrollTo({top:y});inhalt.querySelector(`[data-match="${id}"]`)?.focus({preventScroll:true});});
}

function zonenKlasse(d, platz) {
  const z = d.zonen;
  const oben = new Set([...(z["Aufstieg"] || []), ...(z["Champions League"] || []), ...(z["Meister"] || [])]);
  const mitte = new Set([...(z["Relegation"] || []), ...(z["Relegation oben"] || []), ...(z["Relegation unten"] || [])]);
  const unten = new Set(z["Abstieg"] || []);
  if (unten.has(platz)) return "zone-unten";
  if (mitte.has(platz)) return "zone-mitte";
  if (oben.has(platz)) return "zone-oben";
  return "";
}
const heat = (p) => `background: rgba(var(--seq-rgb), ${Math.min(0.85, p * 0.9).toFixed(3)}); color: ${p > 0.55 ? "#fff" : "inherit"}`;

/* Restprogramm: Ø Elo der verbleibenden Gegner (höher = schwerer) */
function restprogramm(d) {
  const erg = {};
  Object.keys(d.teams).forEach((id) => { erg[id] = { n: 0, summe: 0 }; });
  for (const s of d.spiele) {
    if (s.beendet) continue;
    if (erg[s.heim]) { erg[s.heim].n++; erg[s.heim].summe += team(s.gast).elo || 0; }
    if (erg[s.gast]) { erg[s.gast].n++; erg[s.gast].summe += team(s.heim).elo || 0; }
  }
  const liste = Object.entries(erg).filter(([, v]) => v.n).map(([id, v]) => [id, v.summe / v.n]);
  liste.sort((a, b) => b[1] - a[1]);
  liste.forEach(([id, w], i) => { erg[id].schnitt = w; erg[id].rang = i + 1; });
  return erg;
}

/* Formtabelle: nur die letzten 5 beendeten Spiele jedes Teams */
function formtabelle(d, anzahl = 5) {
  const spiele = d.spiele.filter((s) => s.beendet && s.erg).sort((a, b) => b.anstoss.localeCompare(a.anstoss));
  return Object.keys(d.teams).map((id) => {
    id = +id;
    const letzte = spiele.filter((s) => s.heim === id || s.gast === id).slice(0, anzahl);
    const z = { id, sp: letzte.length, pkt: 0, tore: 0, gegentore: 0, form: [] };
    letzte.slice().reverse().forEach((s) => {
      const heim = s.heim === id, [a, b] = heim ? s.erg : [s.erg[1], s.erg[0]];
      z.tore += a; z.gegentore += b;
      const e = a > b ? "S" : a === b ? "U" : "N";
      z.pkt += { S: 3, U: 1, N: 0 }[e];
      z.form.push({ e, txt: `${s.st}. ST ${heim ? "gegen" : "bei"} ${team(heim ? s.gast : s.heim).kurz} ${a}:${b}` });
    });
    return z;
  }).sort((x, y) => y.pkt - x.pkt || (y.tore - y.gegentore) - (x.tore - x.gegentore) || y.tore - x.tore);
}

function zeichneTabelle() {
  const d = daten();
  const rest = restprogramm(d);
  const tab = tabelleJetzt(d);
  const liveAktiv = d.spiele.some((s) => s.live);
  const sim = ZUSTAND.liveSim[d.liga] || d.simulation;
  const simLive = !!ZUSTAND.liveSim[d.liga] && liveAktiv;
  const zonen = Object.keys(d.zonen);
  const T = Object.keys(d.teams).length;
  const sortiert = Object.keys(sim).map(Number).sort((a, b) => sim[a].platz_schnitt - sim[b].platz_schnitt);

  const zeilenJetzt = tab.map((z) => `<tr class="${zonenKlasse(d, z.platz)}">
    <td>${z.platz}</td><td class="l teamzelle">${logo(team(z.id))}<span>${esc(team(z.id).kurz)}</span>${z.live ? ' <span class="badge live">Live</span>' : ""}</td>
    <td>${z.sp}</td><td>${z.s}</td><td>${z.u}</td><td>${z.n}</td><td>${z.tore}:${z.gegentore}</td><td>${z.tore - z.gegentore > 0 ? "+" : ""}${z.tore - z.gegentore}</td><td><b>${z.pkt}</b></td></tr>`).join("");

  const zeilenProg = sortiert.map((id, i) => {
    const s = sim[id];
    const spanne = s.punkte_p10 != null ? `<span class="muted small"> (${s.punkte_p10}–${s.punkte_p90})</span>` : "";
    const verteilung = `<div class="pos-heat" style="grid-template-columns: repeat(${T}, 1fr)" data-tip="Wie oft auf welchem Platz: links Platz 1, rechts Platz ${T}. Je dunkler, desto häufiger.">${s.plaetze.map((p, r) => `<div style="${heat(Math.min(1, p * 2.2))}" data-tip="Platz ${r + 1}: ${pct(p, 1)}"></div>`).join("")}</div>`;
    return `<tr class="${zonenKlasse(d, i + 1)}"><td>${i + 1}</td>
      <td class="l teamzelle">${logo(team(id))}<span>${esc(team(id).kurz)}</span></td>
      <td>${zahl(s.punkte_schnitt, 1)}${spanne}</td>
      ${zonen.map((z) => `<td class="heat" style="${heat(s.zonen[z])}">${s.zonen[z] < 0.001 ? "–" : s.zonen[z] > 0.999 ? "✓" : pct(s.zonen[z], s.zonen[z] < 0.1 ? 1 : 0)}</td>`).join("")}
      ${restZelle(id)}
      <td class="l">${verteilung}</td></tr>`;
  }).join("");

  function restZelle(id) {
    const r = rest[id];
    if (!r?.n) return `<td class="muted">–</td>`;
    const schwer = r.rang <= Math.ceil(T / 4), leicht = r.rang > T - Math.ceil(T / 4);
    return `<td data-tip="${esc(`${r.n} Spiele, ${r.rang}. schwerstes Restprogramm von ${T}`)}">${Math.round(r.schnitt)}${schwer ? ' <span class="badge falsch">schwer</span>' : leicht ? ' <span class="badge ok">leicht</span>' : ""}</td>`;
  }

  const form = formtabelle(d);
  const zeilenForm = form.map((z, i) => `<tr><td>${i + 1}</td>
    <td class="l teamzelle">${logo(team(z.id))}<span>${esc(team(z.id).kurz)}</span></td>
    <td class="l"><div class="form" style="margin:0">${z.form.map((f) => `<span class="${f.e}" data-tip="${esc(f.txt)}">${f.e}</span>`).join("")}</div></td>
    <td>${z.tore}:${z.gegentore}</td><td><b>${z.pkt}</b></td></tr>`).join("");

  const modi=[["aktuell","Aktuell"],["prognose","Saisonprognose"],["form","Form"]];
  inhalt.innerHTML = `
    <div class="score-segments score-table-switch" aria-label="Tabellenansicht">${modi.map(([v,n])=>`<button data-tabellenmodus="${v}" aria-pressed="${ZUSTAND.tabellenmodus===v}">${n}</button>`).join("")}</div>
    <section data-tabellenpanel="aktuell">
    <div class="abschnitt"><h3>Aktuelle Tabelle ${liveAktiv ? '<span class="badge live">Live</span>' : ""}</h3>
      <span class="small muted">${liveAktiv ? "laufende Spiele mit aktuellem Stand" : ""}</span></div>
    <div class="card tabelle-wrap"><table class="t">
      <thead><tr><th>#</th><th class="l">Team</th><th>Sp</th><th>S</th><th>U</th><th>N</th><th>Tore</th><th>Diff</th><th>Pkt</th></tr></thead>
      <tbody>${zeilenJetzt}</tbody></table></div></section>
    <section data-tabellenpanel="prognose"><liga-rechner></liga-rechner><div class="abschnitt"><h3>Tabellenprognose ${simLive ? '<span class="badge live">Live</span>' : ""}</h3>
      <span class="small muted">${simLive ? `Live neu simuliert (${LIVE_SIMULATIONEN.toLocaleString("de")} Durchläufe), ${ZUSTAND.liveStand.toLocaleTimeString("de")}` : `${(d.simulationen || 10000).toLocaleString("de")} simulierte Restsaisons, Stand ${datum(d.stand)}`}</span></div>
    <p class="hinweis">Wahrscheinlichkeit für jede Zone am Saisonende. Rechts die Verteilung über alle Plätze (links = Platz 1); dunkler = wahrscheinlicher.</p>
    <div class="card tabelle-wrap"><table class="t">
      <thead><tr><th>#</th><th class="l">Team</th><th>Ø Pkt.</th>${zonen.map((z) => `<th>${esc(z)}</th>`).join("")}<th data-tip="Durchschnittliche Stärke (Elo) der restlichen Gegner – höher = schwereres Restprogramm">Restprogramm</th><th class="l">Plätze 1–${T}</th></tr></thead>
      <tbody>${zeilenProg}</tbody></table></div>
    ${d.simulation_sensitivitaet && !simLive ? `<details class="mehr card"><summary>Wie empfindlich ist die Tabellenprognose?</summary><div class="mehr-inhalt"><p class="small">Zusätzliche ${(d.sensitivitaet_n || 20000).toLocaleString("de")} Simulationen mit gemeinsamem Stärke-Schock je Team (Sigma ${zahl(d.sensitivitaet_sigma,2)}). Szenarioanalyse, kein kalibriertes Konfidenzintervall.</p><div class="tabelle-wrap"><table class="t"><thead><tr><th class="l">Team</th><th>Ø Punkte Basis</th><th>Ø Punkte Szenario</th>${zonen.map(z=>`<th>${esc(z)} Δ</th>`).join("")}</tr></thead><tbody>${sortiert.filter(id=>d.simulation_sensitivitaet[id]).map(id=>{const a=sim[id],b=d.simulation_sensitivitaet[id];return `<tr><td class="l">${esc(team(id).kurz)}</td><td>${zahl(a.punkte_schnitt,1)}</td><td>${zahl(b.punkte_schnitt,1)}</td>${zonen.map(z=>`<td>${zahl(100*(b.zonen[z]-a.zonen[z]),1)} PP</td>`).join("")}</tr>`}).join("")}</tbody></table></div></div></details>` : ""}
    <p class="hinweis small" style="margin-top:6px">Restprogramm: durchschnittlicher Elo-Wert der verbleibenden Gegner. „schwer“ / „leicht“ = oberstes / unterstes Viertel der Liga.</p>
    </section><section data-tabellenpanel="form"><div class="abschnitt"><h3>Formtabelle</h3><span class="small muted">nur die letzten 5 Spiele</span></div>
    <div class="card tabelle-wrap"><table class="t">
      <thead><tr><th>#</th><th class="l">Team</th><th class="l">Form</th><th>Tore</th><th>Pkt</th></tr></thead>
      <tbody>${zeilenForm}</tbody></table></div></section>`;
  const umschalten=()=>{inhalt.querySelectorAll("[data-tabellenpanel]").forEach(el=>el.hidden=el.dataset.tabellenpanel!==ZUSTAND.tabellenmodus);inhalt.querySelectorAll("[data-tabellenmodus]").forEach(el=>el.setAttribute("aria-pressed",String(el.dataset.tabellenmodus===ZUSTAND.tabellenmodus)));};
  inhalt.querySelectorAll("[data-tabellenmodus]").forEach(el=>el.addEventListener("click",()=>{ZUSTAND.tabellenmodus=el.dataset.tabellenmodus;umschalten();}));umschalten();
}

function eloChart(t) {
  const v = t.elo_verlauf;
  if (!v.length) return '<div class="muted small">Noch keine Spiele in dieser Saison.</div>';
  const W = 600, H = 220, L = 44, R = 10, O = 12, U = 26;
  const werte = v.map((x) => x.elo);
  let min = Math.min(...werte), max = Math.max(...werte);
  const pad = Math.max(15, (max - min) * 0.15); min -= pad; max += pad;
  const x = (i) => L + (v.length === 1 ? (W - L - R) / 2 : (i / (v.length - 1)) * (W - L - R));
  const y = (e) => O + (1 - (e - min) / (max - min)) * (H - O - U);
  const ticks = []; const schritt = Math.max(10, Math.round((max - min) / 4 / 10) * 10);
  for (let e = Math.ceil(min / schritt) * schritt; e <= max; e += schritt) ticks.push(e);
  const pfad = v.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.elo).toFixed(1)}`).join("");
  return `<div class="chart-box"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Elo-Verlauf von ${esc(t.name)}">
    ${ticks.map((e) => `<line x1="${L}" x2="${W - R}" y1="${y(e)}" y2="${y(e)}" stroke="var(--border)" stroke-width="1"/><text x="${L - 6}" y="${y(e) + 4}" text-anchor="end" font-size="11" fill="var(--text-3)">${e}</text>`).join("")}
    ${v.map((p, i) => (i % Math.ceil(v.length / 10) === 0 || i === v.length - 1) ? `<text x="${x(i)}" y="${H - 6}" text-anchor="middle" font-size="11" fill="var(--text-3)">${p.st}</text>` : "").join("")}
    <path d="${pfad}" fill="none" stroke="var(--heim)" stroke-width="2" stroke-linejoin="round"/>
    ${v.map((p, i) => `<circle cx="${x(i)}" cy="${y(p.elo)}" r="4" fill="var(--heim)" stroke="var(--surface)" stroke-width="2"/>
      <rect x="${x(i) - (W - L - R) / Math.max(v.length, 1) / 2}" y="${O}" width="${(W - L - R) / Math.max(v.length, 1)}" height="${H - O - U}" fill="transparent"
        data-tip="${esc(`${p.st}. Spieltag: ${p.heim ? "gegen" : "bei"} ${team(p.geg).kurz} ${p.tore} (${p.e}) · Elo ${Math.round(p.elo)}`)}"/>`).join("")}
  </svg></div><div class="small muted">Elo-Wert nach jedem Spiel (x-Achse: Spieltag). Fahre über die Punkte für Details.</div>`;
}

function zeichneTeams() {
  const d = daten();
  const ids = Object.keys(d.teams).map(Number).sort((a, b) => d.teams[b].elo - d.teams[a].elo);
  const form = (t) => t.elo_verlauf.slice(-5).map((v) => `<span class="${v.e}" data-tip="${esc(`${v.st}. Spieltag: ${v.tore}`)}">${v.e}</span>`).join("");
  let detail = "";
  if (ZUSTAND.team && d.teams[ZUSTAND.team]) {
    const t = d.teams[ZUSTAND.team];
    const relA = t.angriff - d.liga_staerke.angriff, relD = t.abwehr - d.liga_staerke.abwehr;
    const proz = (x) => `${x >= 0 ? "+" : ""}${Math.round((Math.exp(x) - 1) * 100)} %`;
    const offen = d.spiele.filter((s) => !s.beendet && (s.heim === ZUSTAND.team || s.gast === ZUSTAND.team)).slice(0, 5);
    detail = `<section class="card detail">
      <div class="zeile">${logo(t)}<h3>${esc(t.name)}</h3><button class="icon-btn" id="team-zu">Schließen</button></div>
      <div class="staerke"><span>Elo <b>${t.elo}</b></span><span>Angriff ${proz(relA)} vs. Liga-Schnitt</span><span>Abwehr ${proz(relD)} (weniger Gegentore)</span></div>
      ${eloChart(t)}
      ${t.ausfaelle?.length ? `<div style="margin-top:10px"><b>Ausfälle:</b> ${t.ausfaelle.map((a) => esc(a.name)).join(", ")}</div>` : ""}
      ${offen.length ? `<div style="margin-top:12px"><b>Nächste Spiele</b>${offen.map((s) => {
        const heim = s.heim === ZUSTAND.team, geg = team(heim ? s.gast : s.heim);
        const p = s.prognose?.p; const eigen = p ? (heim ? p[0] : p[2]) : null;
        return `<div class="grund small"><span>${datum(s.anstoss)} · ${heim ? "gegen" : "bei"} ${esc(geg.kurz)}</span><span class="wert">Siegchance ${pct(eigen)}</span></div>`;
      }).join("")}</div>` : ""}
    </section>`;
  }
  inhalt.innerHTML = `${detail}<team-duell></team-duell>
    <p class="hinweis">Sortiert nach Elo-Wert (gemeinsame Skala über alle drei Ligen; Bundesliga-Schnitt etwa 1500). Klick auf ein Team für den Verlauf.</p>
    <div class="team-grid">${ids.map((id) => {
      const t = d.teams[id];
      return `<button class="card team-karte" data-team="${id}"><div class="zeile">${logo(t)}<span class="name">${esc(t.kurz)}</span><span class="elo">${t.elo}</span></div>
        <div class="form">${form(t)}</div></button>`;
    }).join("")}</div>`;
  inhalt.querySelectorAll("[data-team]").forEach((b) => b.addEventListener("click", () => {
    ZUSTAND.team = +b.dataset.team; zeichne(); window.scrollTo({ top: 0, behavior: "smooth" });
  }));
  $("#team-zu")?.addEventListener("click", () => { ZUSTAND.team = null; zeichne(); });
}

function kennzahlTabelle(zeilen) {
  const spalten = [["n", "Spiele", (x) => x], ["tendenz", "Tendenz", (x) => pct(x, 1)], ["differenz", "Tordiff.", (x) => pct(x, 1)],
    ["exakt", "Exakt", (x) => pct(x, 1)], ["punkte_schnitt", "Ø Punkte", (x) => zahl(x, 2)], ["brier", "Brier", (x) => zahl(x, 3)]];
  return `<div class="card tabelle-wrap"><table class="t"><thead><tr><th class="l">Variante</th>${spalten.map((s) => `<th>${s[1]}</th>`).join("")}</tr></thead>
    <tbody>${zeilen.filter(([, k]) => k && k.n).map(([name, k]) => `<tr><td class="l">${name}</td>${spalten.map(([f, , fn]) => `<td>${k[f] == null ? "–" : fn(k[f])}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

/* Horizontale Balken: eine Kennzahl, mehrere Tipper. Grundregel grau als Messlatte. */
function vergleichBalken(zeilen, feld, format, max) {
  const gueltig = zeilen.filter(([, k]) => k && k.n && k[feld] != null);
  if (!gueltig.length) return "";
  const oben = max ?? Math.max(...gueltig.map(([, k]) => k[feld])) * 1.08;
  return `<div class="vbalken">${gueltig.map(([name, k, art]) => `
    <div class="vb-zeile" data-tip="${esc(`${name}: Tendenz ${pct(k.tendenz, 1)} · Tordifferenz ${pct(k.differenz, 1)} · exakt ${pct(k.exakt, 1)} · Ø ${zahl(k.punkte_schnitt, 2)} Pkt. · ${k.n} Spiele`)}">
      <span class="vb-name">${esc(name)}</span>
      <span class="vb-spur"><span class="vb-wert ${art || ""}" style="width:${(k[feld] / oben * 100).toFixed(1)}%"></span></span>
      <span class="vb-zahl">${format(k[feld])}</span>
    </div>`).join("")}</div>`;
}

function zeichneTreffer() {
  const d = daten();
  const tq = ZUSTAND.treffer, bt = ZUSTAND.backtest;
  const tl = tq?.je_liga?.[d.liga] || {};
  const bl = bt?.je_liga?.[d.liga];
  const echt = tl.endprognose?.n ? tl : null;
  // Der Tipp, der überall angezeigt wird (Tab Tippen, Kicktipp-Regel); ältere Daten: Kicktipp-Tipp
  const deinTipp = (k) => (k?.tipprunde?.n ? k.tipprunde : k?.kicktipp);
  const saisons = bt ? bt.saisons.map((s) => `${s}/${String((s + 1) % 100).padStart(2, "0")}`).join(", ") : "";

  // 1) Auf einen Blick: echte Prognosen, sobald genug Spiele da sind, sonst Rückwärtstest
  const basisEcht = echt && deinTipp(echt)?.n >= 30;
  const haupt = basisEcht ? deinTipp(echt) : deinTipp(bl);
  const regel = basisEcht ? echt.grundregel : bl?.grundregel;
  let blick = "";
  if (haupt?.n) {
    const vorsprung = regel ? Math.round((haupt.tendenz - regel.tendenz) * 100) : null;
    const jedes = haupt.exakt > 0 ? Math.round(1 / haupt.exakt) : null;
    blick = `<div class="kpis">
      <div class="card kpi"><div class="label">Tendenz richtig</div><div class="wert">${pct(haupt.tendenz)}</div>
        <div class="vergleich">${vorsprung != null ? `${vorsprung >= 0 ? "+" : ""}${vorsprung} ${Math.abs(vorsprung) === 1 ? "Prozentpunkt" : "Prozentpunkte"} gegenüber „immer 2:1“` : ""}</div></div>
      <div class="card kpi"><div class="label">Kicktipp-Punkte pro Spiel</div><div class="wert">${zahl(haupt.punkte_schnitt, 2)}</div>
        <div class="vergleich">${regel ? `immer 2:1 tippen: ${zahl(regel.punkte_schnitt, 2)}` : ""}</div></div>
      <div class="card kpi"><div class="label">Ergebnis exakt</div><div class="wert">${pct(haupt.exakt)}</div>
        <div class="vergleich">${jedes ? `etwa jedes ${jedes}. Spiel` : ""}</div></div>
    </div>
    <p class="small muted" style="margin:8px 0 0">Grundlage: ${basisEcht ? `${haupt.n} echte, vor Anpfiff gespeicherte Prognosen` : `Rückwärtstest über ${haupt.n} Spiele (${saisons})`}.</p>`;
  }

  // 2) Wer tippt am besten?
  const tipper = (k) => [
    ["Dein Tipp", deinTipp(k), "haupt"],
    ["Nur Rechenmodell", k.endprognose ? k.modell : k.nur_modell_ohne_einfluesse],
    ["Buchmacher, häufigstes Ergebnis", k.markt || k.nur_markt],
    ["KI-Tipp", k.ki],
    ["Immer 2:1", k.grundregel, "regel"],
  ];
  const vergleich = (k) => `
    <div class="zwei-spalten">
      <div class="card" style="padding:12px 14px"><h4 class="mini">Tendenz richtig</h4>${vergleichBalken(tipper(k), "tendenz", (x) => pct(x, 1), 1)}</div>
      <div class="card" style="padding:12px 14px"><h4 class="mini">Kicktipp-Punkte pro Spiel</h4>${vergleichBalken(tipper(k), "punkte_schnitt", (x) => zahl(x, 2), 4)}</div>
    </div>`;

  // 3) Letzte echte Spiele dieser Liga
  const letzte = (tq?.letzte || []).filter((x) => x.liga === d.liga).slice(0, 12);
  const urteil = (t, e) => {
    if (!t) return '<span class="muted">–</span>';
    const ok = tendenz(t[0], t[1]) === tendenz(e[0], e[1]), exakt = t[0] === e[0] && t[1] === e[1];
    const diff = ok && t[0] !== t[1] && t[0] - t[1] === e[0] - e[1];   // bei Remis keine Differenz-Punkte
    const kl = exakt ? "exakt" : diff ? "diff" : ok ? "ok" : "falsch";
    return `<span class="tipp-urteil ${kl}" data-tip="${exakt ? "exakt (4 Pkt.)" : diff ? "Tordifferenz (3 Pkt.)" : ok ? "Tendenz (2 Pkt.)" : "falsch (0 Pkt.)"}">${t[0]}:${t[1]}</span>`;
  };
  const letzteHtml = letzte.length ? `<div class="card tabelle-wrap"><table class="t">
      <thead><tr><th>ST</th><th class="l">Spiel</th><th>Ergebnis</th><th>Dein Tipp</th><th>KI</th></tr></thead>
      <tbody>${letzte.map((x) => `<tr><td>${x.spieltag}</td><td class="l">${esc(team(x.heim).kurz)} – ${esc(team(x.gast).kurz)}</td>
        <td><b>${x.ergebnis[0]}:${x.ergebnis[1]}</b></td><td>${urteil(x.tipps.tipprunde || x.tipps.kicktipp || x.tipps.endprognose, x.ergebnis)}</td><td>${urteil(x.tipps.ki, x.ergebnis)}</td></tr>`).join("")}</tbody></table></div>
      <div class="legende" style="margin-top:8px"><span><i class="tu exakt"></i>exakt</span><span><i class="tu diff"></i>Tordifferenz</span><span><i class="tu ok"></i>Tendenz</span><span><i class="tu falsch"></i>falsch</span></div>` : "";

  // 4) Ligen im Vergleich (Rückwärtstest)
  const ligenHtml = bt ? `<div class="card tabelle-wrap"><table class="t">
      <thead><tr><th class="l">Liga</th><th>Tendenz</th><th>Ø Punkte</th><th>Exakt</th><th>Tendenz bei „immer 2:1“</th></tr></thead>
      <tbody>${ZUSTAND.index.ligen.map((l) => { const k = bt.je_liga[l.id]; if (!k) return ""; return `<tr class="${l.id === d.liga ? "aktiv" : ""}">
        <td class="l">${esc(l.name)}</td><td>${pct(deinTipp(k).tendenz, 1)}</td><td>${zahl(deinTipp(k).punkte_schnitt, 2)}</td><td>${pct(deinTipp(k).exakt, 1)}</td><td class="muted">${pct(k.grundregel.tendenz, 1)}</td></tr>`; }).join("")}</tbody></table></div>` : "";

  // 5) Technik, eingeklappt
  let technik = "";
  if (bt) {
    const e = bt.einfluesse;
    const NAMEN_E = { ruhetage: "Ruhetage", nichts_eigen: "„nichts mehr zu spielen“ (eigene Tore)", nichts_gegner: "„nichts mehr zu spielen“ (Gegentore)",
      form: "Form (letzte 5 Spiele)", elo: "Elo-Stärke", heimstaerke: "persönliche Heimstärke", aufsteiger: "Aufsteiger-Schwung", absteiger: "Absteiger" };
    const getestet = e.einzeln
      ? Object.entries(e.einzeln).sort((a, b) => b[1] - a[1]).map(([k, v]) => `<div class="grund small"><span>${esc(NAMEN_E[k] || k)}${e.aktiv.includes(k) ? " ✓" : ""}</span><span class="wert ${v > 0 ? "pp plus" : v < 0 ? "pp minus" : ""}">${v > 0 ? "besser" : v < 0 ? "schlechter" : "gleich"} um ${zahl(Math.abs(v), 4)}</span></div>`).join("")
      : Object.entries(e.getestet).sort((a, b) => a[1] - b[1]).map(([k, v]) => `<div class="grund small"><span>${k === "ohne" ? "ohne Zusatz-Einflüsse" : k.split("+").map((x) => NAMEN_E[x] || x).join(" + ")}</span><span class="wert">${zahl(v, 4)}</span></div>`).join("");
    const gew = Object.entries(e.quoten_gewichte).map(([k, v]) => `<div class="grund small"><span>${Math.round(k * 100)} % Quoten${+k === e.quoten_gewicht ? " ✓" : ""}</span><span class="wert">${zahl(v, 4)}</span></div>`).join("");
    technik = `
      <details class="mehr card technik"><summary>Alle Kennzahlen des Rückwärtstests</summary><div class="mehr-inhalt">
        ${kennzahlTabelle([["Dein Tipp", deinTipp(bl)], ["Häufigstes Ergebnis statt Punkte-Tipp", bl?.modell], ["Modell ohne Einflüsse/Quoten", bl?.nur_modell_ohne_einfluesse], ["Nur Buchmacher", bl?.nur_markt], ["Immer 2:1", bl?.grundregel]])}
        <div class="small muted">Tordiff. = Tendenz und Tordifferenz richtig. Brier = Güte der Prozentangaben, 0 = perfekt, kleiner = besser.</div></div></details>
      <details class="mehr card technik"><summary>Wie sich das Modell selbst einstellt</summary><div class="mehr-inhalt">
        <div class="small">Die Optimierung erfolgt auf älteren Spielzeiten; die ausgewiesene Testspielzeit wird nicht zur Auswahl verwendet. Jede Woche prüft der Rückwärtstest, welche Zusatz-Einflüsse und wie viel Buchmacher-Anteil die Prognosen verbessern. Die Einflüsse werden Schritt für Schritt dazugenommen: immer der, der am meisten bringt, solange er den Log-Loss um mindestens 0,001 senkt (kleiner = besser). ✓ = aktiv. Stand ${esc(datum(bt.stand))}.</div>
        <div><h4>Einflüsse einzeln getestet (Log-Loss gegenüber ohne)</h4>${getestet}<div class="small" style="margin-top:4px">Aktiv: <b>${e.aktiv.length ? e.aktiv.map((x) => NAMEN_E[x] || x).join(", ") : "keine"}</b></div></div>
        <div><h4>Anteil Buchmacherquoten (${e.spiele_mit_quoten} Spiele mit historischen Quoten)</h4>${gew}<div class="small" style="margin-top:4px">Gewählt: <b>${Math.round(e.quoten_gewicht * 100)} %</b></div></div>
      </div></details>`;
  }
  if (bt?.modellvergleich?.[d.liga]) {
    const modelle = bt.modellvergleich[d.liga];
    const aktiv = bt.einfluesse?.ensemble_liga?.[d.liga];
    const gewicht = bt.einfluesse?.quoten_gewicht_liga?.[d.liga];
    const rows = Object.entries(modelle).filter(([,v]) => v.n).sort((a,b) => a[1].logloss - b[1].logloss);
    const kal = bl?.modell?.kalibrierung;
    const plot = (bins, name) => {
      const x = p => 26 + p*160, y = p => 174 - p*160;
      return `<div><h4 class="mini">${esc(name)}</h4><svg viewBox="0 0 202 201" role="img" aria-label="Kalibrierung ${esc(name)}: Prognose horizontal, beobachtete Häufigkeit vertikal" style="width:100%;max-width:230px"><path d="M26 14V174H186 M26 174L186 14" stroke="currentColor" fill="none" opacity=".4"/><g fill="currentColor" font-size="9"><text x="26" y="188">0 %</text><text x="160" y="188">100 %</text><text x="0" y="19">100 %</text></g>${bins.filter(b => b.n > 0).map(b => `<circle cx="${x(b.prognose)}" cy="${y(b.real)}" r="${Math.min(7, 2+Math.sqrt(b.n)/4)}" fill="#4387c7"><title>Prognose ${pct(b.prognose)}, real ${pct(b.real)}, n=${b.n}</title></circle>`).join("")}</svg></div>`;
    };
    technik += `<details class="mehr card technik"><summary>Unabhängiger Modellvergleich und Kalibrierung</summary><div class="mehr-inhalt">
      <p class="small">Testjahr: ${esc(String(bt.saisons?.join(", ") || "–"))}. Optimierung: ${esc(String(bt.optimierungs_saisons?.join(", ") || "–"))}. Log-Loss und Brier: kleiner ist besser. xG und LightGBM sind Vergleichsmodelle, nicht automatisch aktiv.</p>
      <p class="small">Aktives Ensemble: ${aktiv ? esc(aktiv.modell) + " · " + pct(aktiv.gewicht) : "Dixon-Coles allein"}. Quotenanteil dieser Liga: ${gewicht == null ? "–" : pct(gewicht)}. Verfügbare xG-Spiele (alle Ligen): ${bt.xg_spiele || 0}.</p>
      <div class="tabelle-wrap"><table class="t"><thead><tr><th class="l">Modell</th><th>Spiele</th><th>Log-Loss</th><th>Brier</th><th>Ø Punkte</th></tr></thead><tbody>${rows.map(([name,v]) => `<tr><td class="l">${esc(name)}</td><td>${v.n}</td><td>${zahl(v.logloss,4)}</td><td>${zahl(v.brier,4)}</td><td>${zahl(v.punkte_schnitt,3)}</td></tr>`).join("")}</tbody></table></div>
      ${kal ? `<p class="small">Kalibrierung der Endprognose: nahe der Diagonalen = verlässlich; Punktgröße = Stichprobe.</p><div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(125px,1fr));gap:8px">${kal.map((b,i) => plot(b,["Heimsieg","Remis","Auswärtssieg"][i])).join("")}</div>` : ""}
      </div></details>`;
  }
  // Einmalige historische Versuche (nicht aktuelle Testwerte).
  // Eingebaut wird nur, was mehr Punkte bringt.
  const versuche = [
    ["Buchmacherquoten statt nur Rechenmodell", "1,28 → 1,34", true],
    ["Tipp mit den meisten erwarteten Kicktipp-Punkten statt wahrscheinlichstem Ergebnis", "1,339 → 1,342", true],
    ["Über/Unter-2,5-Tore-Quoten für die Ergebniswahl", "1,342 → 1,331", false],
    ["Schüsse aufs Tor für die Teamstärke (Idee hinter Kickform)", "1,342 → 1,336 bis 1,345", false],
  ];
  technik += `
      <details class="mehr card technik"><summary>Historische Modellversuche (ältere Testdaten)</summary><div class="mehr-inhalt">
        <div class="small">Ältere Vergleichswerte aus 1.836 Spielen der 1./2. Bundesliga; nicht mit dem neuen getrennten Testjahr gleichsetzen. Die aktuelle Bewertung steht im Modellvergleich.</div>
        ${versuche.map(([was, wert, drin]) => `<div class="grund small"><span>${drin ? "✓" : "✗"} ${esc(was)}</span><span class="wert">${esc(wert)}</span></div>`).join("")}
        <div class="small muted">✓ eingebaut · ✗ verworfen. Die Zusatz-Einflüsse (Form, Elo, Ruhetage …) prüft der Rückwärtstest jede Woche neu, siehe oben.</div>
        <div class="small muted">Tabellenprognose: ${(d.simulationen || 10000).toLocaleString("de")} simulierte Restsaisons (Zufallsschwankung etwa ±${d.simulationen >= 100000 ? "0,3" : "1"} Prozentpunkte). Einzelne Spiele werden nicht simuliert, sondern exakt berechnet.</div>
      </div></details>
      <details class="mehr card technik"><summary>Selbst nachprüfen</summary><div class="mehr-inhalt">
        <div class="small">Alles ist offen einsehbar:</div>
        <div class="grund small"><span>Jeder Tipp vor Anpfiff, mit Zeitstempel</span><a class="wert" href="${QUELLE}/commits/main/data/archiv/prognosen.json" target="_blank" rel="noopener">Verlauf ↗</a></div>
        <div class="grund small"><span>Ergebnisse des Rückwärtstests</span><a class="wert" href="${QUELLE}/blob/main/data/backtest.json" target="_blank" rel="noopener">Datei ↗</a></div>
        <div class="grund small"><span>Rechenweg (Programmcode)</span><a class="wert" href="${QUELLE}/tree/main/prognose" target="_blank" rel="noopener">Code ↗</a></div>
        <div class="grund small"><span>Spieldaten</span><a class="wert" href="https://www.openligadb.de" target="_blank" rel="noopener">OpenLigaDB ↗</a></div>
        <div class="grund small"><span>Quoten (1./2. BL)</span><a class="wert" href="https://www.football-data.co.uk/germanym.php" target="_blank" rel="noopener">football-data ↗</a></div>
        <div class="small muted">Ein gespeicherter Tipp wird nach Anpfiff nie mehr geändert – der Verlauf auf GitHub zeigt jede Änderung davor.</div>
      </div></details>`;

  const stichtage = tq?.stichtage?.je_liga?.[d.liga];
  const stichtagHtml = stichtage ? `<section class="card audit-panel">
    <h4>72 / 24 Stunden vor Anpfiff</h4>
    <p class="small muted">Nur tatsächlich gespeicherte Prognosen, höchstens 6 Stunden vor dem jeweiligen Stichtag. Direkter Vergleich nur bei denselben Spielen.</p>
    <div class="audit-grid">${[72,24].map(h => `<div><span class="small muted">${h} Stunden</span><strong>${stichtage.abdeckung[h]} / ${stichtage.n_gesamt}</strong><span class="small">mit gültigem Stand</span></div>`).join("")}</div>
    ${stichtage.n_paare ? `<p class="small"><b>${stichtage.n_paare} direkt vergleichbare Spiele</b></p>
    ${kennzahlTabelle([["72 Stunden", stichtage.vergleich["72"]], ["24 Stunden", stichtage.vergleich["24"]]])}` : '<p class="small muted">Noch keine vergleichbaren Spielpaare. Fehlende historische Stände werden nicht erfunden.</p>'}
    ${stichtage.n_paare > 0 && stichtage.n_paare < 30 ? '<p class="small muted">Kleine Stichprobe: Ergebnisse sind vorläufig.</p>' : ''}
    </section>` : '<p class="card hinweis-karte">Stichtagsdaten noch nicht verfügbar. Sie erscheinen nach dem nächsten Datenlauf.</p>';
  inhalt.innerHTML = `
    <div class="abschnitt"><h3>Auf einen Blick</h3><span class="small muted">${esc(d.name)}</span></div>
    ${blick || '<div class="card leer">Noch keine Auswertung vorhanden.</div>'}

    <div class="abschnitt"><h3>Echte Prognosen</h3><span class="small muted">vor Anpfiff eingefroren</span></div>
    ${echt ? paarvergleich(tq.direktvergleich?.[d.liga]) + (letzteHtml ? `<h4 class="mini" style="margin:14px 0 6px">Letzte Spiele</h4>${letzteHtml}` : "")
      : `<div class="card hinweis-karte">Noch keine abgeschlossenen Spiele mit gespeicherter Prognose. Ab jetzt wird vor jedem Anpfiff festgehalten, was das Tool tippt – hier erscheint dann Spiel für Spiel, was getroffen wurde.</div>`}

    <div class="abschnitt"><h3>Prognose-Zeitpunkte</h3><span class="small muted">echte Archivdaten</span></div>
    ${stichtagHtml}

    ${bl ? `<div class="abschnitt"><h3>Rückwärtstest</h3><span class="small muted">${saisons}, nur mit dem Wissen vor jedem Spiel</span></div>
    ${vergleich(bl)}
    <div class="abschnitt"><h3>Ligen im Vergleich</h3><span class="small muted">dein Tipp im Rückwärtstest</span></div>
    ${ligenHtml}` : ""}

    <div style="display:grid;gap:10px;margin-top:22px">${technik}</div>
    <p class="small muted" style="margin-top:12px">Kicktipp-Punkte: 4 exakt, 3 richtige Tordifferenz (nicht bei Remis), 2 richtige Tendenz. Für alle Werte über einen Balken fahren (Handy: antippen).</p>`;
}


/* ---------- Statistik: Zahlen der laufenden Saison, verglichen mit den 5 Vorjahren ---------- */
function ligaStatistik(d) {
  const fertig = d.spiele.filter((s) => s.beendet && s.erg).sort((a, b) => a.anstoss.localeCompare(b.anstoss));
  const n = fertig.length;
  const st = { n, tore: 0, anteile: [0, 0, 0], ueber25: 0, beide: 0, ergebnisse: {}, minuten: [0, 0, 0, 0, 0, 0],
    minutenSpiele: 0, schuetzen: {}, teams: {} };
  const tm = (id) => (st.teams[id] ||= { id, heimPkt: 0, heimSp: 0, auswPkt: 0, auswSp: 0, tore: 0, gegen: 0, zuNull: 0, spaet: 0, folge: [] });
  for (const s of fertig) {
    const [a, b] = s.erg, h = tm(s.heim), g = tm(s.gast);
    st.tore += a + b; st.anteile[tendenz(a, b)]++;
    if (a + b > 2) st.ueber25++;
    if (a && b) st.beide++;
    const e = `${a}:${b}`; st.ergebnisse[e] = (st.ergebnisse[e] || 0) + 1;
    h.heimSp++; g.auswSp++;
    h.heimPkt += a > b ? 3 : a === b ? 1 : 0; g.auswPkt += b > a ? 3 : a === b ? 1 : 0;
    h.tore += a; h.gegen += b; g.tore += b; g.gegen += a;
    if (!b) h.zuNull++;
    if (!a) g.zuNull++;
    h.folge.push(tendenz(a, b) === 0 ? "S" : a === b ? "U" : "N");
    g.folge.push(tendenz(a, b) === 2 ? "S" : a === b ? "U" : "N");
    // Tore mit Minute: nur Spiele, deren Torliste vollständig ist
    const tore = s.tore || [];
    if (tore.length === a + b && tore.every((x) => x.minute != null)) {
      st.minutenSpiele++;
      let vh = 0, vg = 0;
      for (const x of tore) {
        st.minuten[Math.min(5, Math.floor((Math.max(1, x.minute) - 1) / 15))]++;
        const fuerHeim = x.heim > vh; vh = x.heim; vg = x.gast;
        const wer = fuerHeim ? h : g;
        if (x.minute > 75) wer.spaet++;
        if (x.eigentor || !x.name) continue;
        const k = `${x.name}|${wer.id}`;
        const z = (st.schuetzen[k] ||= { name: x.name, team: wer.id, tore: 0, elf: 0 });
        z.tore++; if (x.elfmeter) z.elf++;
      }
    }
  }
  const serie = (f, ok) => { let k = 0; for (let i = f.length - 1; i >= 0 && ok(f[i]); i--) k++; return k; };
  Object.values(st.teams).forEach((x) => {
    x.ungeschlagen = serie(x.folge, (r) => r !== "N");
    x.sieglos = serie(x.folge, (r) => r !== "S");
  });
  return st;
}

function zeichneStatistik() {
  const d = daten(), st = ligaStatistik(d), v = d.statistik_vorjahre;
  if (!st.n) { inhalt.innerHTML = '<div class="card leer">Diese Saison wurde noch kein Spiel beendet.</div>'; return; }
  const vj = v?.n ? `${v.saisons[0]}–${String((v.saisons[v.saisons.length - 1] + 1) % 100).padStart(2, "0")}` : "";
  const vergleich = (jetzt, vorher, fmt) => (vorher == null ? "" : `Vorjahre ${fmt(vorher)} ${jetzt > vorher + 0.005 ? "↑" : jetzt < vorher - 0.005 ? "↓" : "="}`);
  const kpi = (label, wert, fmt, vorher, tip) => `<div class="card kpi"${tip ? ` data-tip="${esc(tip)}"` : ""}><div class="label">${label}</div><div class="wert">${fmt(wert)}</div><div class="vergleich">${vergleich(wert, vorher, fmt)}</div></div>`;
  const anteile = st.anteile.map((x) => x / st.n);
  const p1 = (x) => pct(x);

  // Häufigste Ergebnisse
  const top = Object.entries(st.ergebnisse).sort((a, b) => b[1] - a[1]).slice(0, 8);
  const maxE = top[0][1] / st.n;
  const ergebnisseHtml = top.map(([e, k]) => {
    const anteil = k / st.n, alt = v?.ergebnisse?.[e];
    return `<div class="erg-zeile" data-tip="${esc(`${e}: ${k} von ${st.n} Spielen (${pct(anteil, 1)})${alt != null ? ` · Vorjahre ${pct(alt, 1)}` : ""}`)}">
      <span class="erg-name">${e}</span>
      <span class="vb-spur"><span class="vb-wert" style="width:${(anteil / maxE * 100).toFixed(1)}%"></span></span>
      <span class="erg-zahl">${pct(anteil)}</span><span class="erg-alt muted">${alt != null ? pct(alt) : "–"}</span></div>`;
  }).join("");

  // Tore nach Spielminute
  const minSumme = st.minuten.reduce((a, b) => a + b, 0);
  const maxM = Math.max(...st.minuten, 1);
  const namen = ["1–15", "16–30", "31–45", "46–60", "61–75", "76–90"];
  const minutenHtml = minSumme ? `<div class="saeulen" role="img" aria-label="Tore nach Spielminute">${st.minuten.map((k, i) => `
      <div class="saeule" data-tip="${esc(`${namen[i]}. Minute${i === 2 || i === 5 ? " inkl. Nachspielzeit" : ""}: ${k} Tore (${pct(k / minSumme, 1)})`)}">
        <span class="saeule-wert">${pct(k / minSumme)}</span>
        <span class="saeule-spur"><span style="height:${(k / maxM * 100).toFixed(1)}%"></span></span>
        <span class="saeule-name">${namen[i]}</span></div>`).join("")}</div>
      <div class="small muted" style="margin-top:6px">${minSumme} Tore aus ${st.minutenSpiele} von ${st.n} Spielen mit vollständiger Torliste</div>` : '<div class="small muted">Keine Torminuten verfügbar.</div>';

  // Torjäger
  const jaeger = Object.values(st.schuetzen).sort((a, b) => b.tore - a.tore || a.elf - b.elf).slice(0, 10);
  const jaegerHtml = jaeger.length ? `<div class="card tabelle-wrap"><table class="t"><thead><tr><th>#</th><th class="l">Spieler</th><th>Tore</th><th data-tip="davon Elfmeter">Elfm.</th></tr></thead><tbody>
    ${jaeger.map((x, i) => `<tr><td>${i + 1}</td><td class="l teamzelle">${logo(team(x.team))}<span>${esc(x.name)}</span></td><td><b>${x.tore}</b></td><td class="muted">${x.elf || ""}</td></tr>`).join("")}</tbody></table></div>` : "";

  // Heim- und Auswärtstabelle
  const reihen = Object.values(st.teams).sort((a, b) => (b.heimPkt + b.auswPkt) - (a.heimPkt + a.auswPkt) || (b.tore - b.gegen) - (a.tore - a.gegen));
  const sp = (x) => x.heimSp + x.auswSp;
  const teamTab = `<div class="card tabelle-wrap"><table class="t"><thead><tr><th class="l">Team</th>
      <th data-tip="Punkte in Heimspielen (Spiele)">Heim</th><th data-tip="Punkte in Auswärtsspielen (Spiele)">Ausw.</th>
      <th data-tip="Tore pro Spiel">Tore</th><th data-tip="Gegentore pro Spiel">Gegent.</th><th data-tip="Spiele ohne Gegentor">Zu 0</th></tr></thead><tbody>
    ${reihen.map((x) => `<tr><td class="l teamzelle">${logo(team(x.id))}<span>${esc(team(x.id).kurz)}</span></td>
      <td>${x.heimPkt} <span class="muted">(${x.heimSp})</span></td><td>${x.auswPkt} <span class="muted">(${x.auswSp})</span></td>
      <td>${zahl(x.tore / sp(x), 1)}</td><td>${zahl(x.gegen / sp(x), 1)}</td><td>${x.zuNull}</td></tr>`).join("")}</tbody></table></div>`;

  // Serien und Auffälliges
  const bester = (f, filter = () => true) => reihen.filter(filter).sort((a, b) => f(b) - f(a))[0];
  const rek = [
    ["Beste Offensive", bester((x) => x.tore / sp(x)), (x) => `${zahl(x.tore / sp(x), 2)} Tore pro Spiel`],
    ["Beste Abwehr", bester((x) => -x.gegen / sp(x)), (x) => `${zahl(x.gegen / sp(x), 2)} Gegentore pro Spiel`],
    ["Stärkstes Heimteam", bester((x) => x.heimPkt / Math.max(1, x.heimSp)), (x) => `${zahl(x.heimPkt / Math.max(1, x.heimSp), 2)} Punkte pro Heimspiel`],
    ["Stärkstes Auswärtsteam", bester((x) => x.auswPkt / Math.max(1, x.auswSp)), (x) => `${zahl(x.auswPkt / Math.max(1, x.auswSp), 2)} Punkte pro Auswärtsspiel`],
    ["Längste Serie ohne Niederlage", bester((x) => x.ungeschlagen), (x) => `${x.ungeschlagen} Spiele in Folge`],
    ["Längste Serie ohne Sieg", bester((x) => x.sieglos), (x) => `${x.sieglos} Spiele in Folge`],
    ["Meiste Tore ab der 76. Minute", bester((x) => x.spaet), (x) => `${x.spaet} Tore`],
  ].filter(([, x]) => x).map(([titel, x, text]) => `<div class="rekord"><div class="rekord-titel">${esc(titel)}</div>
    <div class="rekord-wert"><span class="teamzelle-klein">${logo(team(x.id))}<b>${esc(team(x.id).kurz)}</b></span><span class="muted">${esc(text(x))}</span></div></div>`).join("");

  inhalt.innerHTML = `
    <div class="abschnitt"><h3>Auf einen Blick</h3><span class="small muted">${esc(d.name)}, ${st.n} Spiele dieser Saison${vj ? ` · Vergleich: Schnitt ${vj}` : ""}</span></div>
    <div class="kpis">
      ${kpi("Tore pro Spiel", st.tore / st.n, (x) => zahl(x, 2), v?.tore_schnitt)}
      ${kpi("Heimsiege", anteile[0], p1, v?.anteile?.[0])}
      ${kpi("Unentschieden", anteile[1], p1, v?.anteile?.[1])}
      ${kpi("Über 2,5 Tore", st.ueber25 / st.n, p1, v?.ueber25, "Spiele mit mindestens 3 Toren")}
      ${kpi("Beide treffen", st.beide / st.n, p1, v?.beide_treffen, "Spiele, in denen beide Teams mindestens ein Tor schießen")}
    </div>

    <div class="abschnitt"><h3>Wie Spiele ausgehen</h3><span class="small muted">Heimsieg / Remis / Auswärtssieg</span></div>
    <div class="card" style="padding:12px 14px;display:grid;gap:12px">
      <div><div class="small" style="margin-bottom:4px"><b>Diese Saison</b></div>${balken(anteile)}</div>
      ${v?.n ? `<div><div class="small muted" style="margin-bottom:4px">Schnitt ${vj} (${v.n} Spiele)</div>${balken(v.anteile)}</div>` : ""}
    </div>

    <div class="abschnitt"><h3>Häufigste Ergebnisse</h3><span class="small muted">diese Saison · rechts: Vorjahre</span></div>
    <div class="card" style="padding:12px 14px">${ergebnisseHtml}
      <div class="small muted" style="margin-top:8px">Für Kicktipp: Ein Tipp auf ein häufiges Ergebnis bringt öfter die 4 Punkte – den passenden Tipp pro Spiel rechnet der Tab Tippen aus.</div></div>

    <div class="abschnitt"><h3>Wann die Tore fallen</h3><span class="small muted">Anteil der Tore nach Spielminute</span></div>
    <div class="card" style="padding:12px 14px">${minutenHtml}</div>

    <div class="abschnitt"><h3>Serien und Auffälliges</h3></div>
    <div class="card" style="padding:12px 14px">${rek}</div>

    ${jaegerHtml ? `<div class="abschnitt"><h3>Torjäger</h3><span class="small muted">ohne Eigentore</span></div>${jaegerHtml}` : ""}

    <div class="abschnitt"><h3>Heim und auswärts</h3><span class="small muted">Punkte (Spiele) und Tore pro Spiel</span></div>
    ${teamTab}
    <p class="small muted" style="margin-top:12px">Alle Zahlen aus den Ergebnissen von OpenLigaDB. Für Details über einen Wert fahren (Handy: antippen).</p>`;
}

/* ---------- Tipprunde: Punkteregel, Tippzettel, Bonusfragen ---------- */
const REGEL_VORLAGEN = {
  kicktipp: { name: "Kicktipp (4 / 3 / 2)", exakt: 4, diff: 3, tendenz: 2, remisDiff: false },
  klassisch: { name: "Klassisch (3 / 2 / 1)", exakt: 3, diff: 2, tendenz: 1, remisDiff: true },
  einfach: { name: "Einfach (3 exakt / 1 Tendenz)", exakt: 3, diff: 1, tendenz: 1, remisDiff: true },
};
function ladeRegel() {
  try {
    const r = JSON.parse(localStorage.getItem("fp-regel") || "null");
    if (r && [r.exakt, r.diff, r.tendenz].every((x) => Number.isFinite(x))) {
      // gespeicherte Vorlage immer auf den aktuellen Stand bringen
      return REGEL_VORLAGEN[r.vorlage] ? { ...r, ...REGEL_VORLAGEN[r.vorlage] } : r;
    }
  } catch { /* egal */ }
  return { ...REGEL_VORLAGEN.kicktipp, vorlage: "kicktipp", modus: "punkte" };
}
function speichereRegel(r) { try { localStorage.setItem("fp-regel", JSON.stringify(r)); } catch { /* egal */ } }

function punkteFuer(a, b, i, j, r) {
  if (a === i && b === j) return r.exakt;
  if (tendenz(a, b) !== tendenz(i, j)) return 0;
  if (a - b === i - j && (a !== b || r.remisDiff)) return r.diff;
  return r.tendenz;
}

/* Bester Tipp für eine Punkteregel. modus "punkte": Buchmacher voll nutzen (wenn vorhanden). */
function besterTipp(sp, r) {
  const p = sp.prognose;
  const markt = r.modus === "punkte" && p.p_markt;
  const ziel = markt ? p.p_markt : p.p;
  const m = passeAn(matrix(p.lam, p.mu, p.rho, 10), ziel);
  let best = null;
  const alle = [];
  for (let a = 0; a <= 5; a++) {
    for (let b = 0; b <= 5; b++) {
      let e = 0;
      for (let i = 0; i < m.length; i++) for (let j = 0; j < m.length; j++) e += m[i][j] * punkteFuer(a, b, i, j, r);
      alle.push({ tipp: [a, b], erw: e });
      if (!best || e > best.erw + 1e-12) best = { tipp: [a, b], erw: e };
    }
  }
  const sortiert=alle.sort((x,y)=>y.erw-x.erw);
  const strategie=r.strategie||"punkte";
  if(strategie==="tendenz") {
    const k=ziel.indexOf(Math.max(...ziel));
    best=sortiert.find(x=>tendenz(...x.tipp)===k)||best;
  } else if(strategie==="exakt") {
    best=sortiert.reduce((a,b)=>m[b.tipp[0]][b.tipp[1]]>m[a.tipp[0]][a.tipp[1]]?b:a);
  }
  best={...best};
  best.rangliste=sortiert.slice(0,4);
  best.ergebnisse = m.flatMap((z, i) => z.map((w, j) => ({ e: `${i}:${j}`, p: w }))).sort((x, y) => y.p - x.p).slice(0, 6);
  best.p = ziel;
  best.quelle = markt ? "Buchmacher" : (p.p_markt && p.quoten_gewicht > 0 ? "Gemischt" : "Modell");
  best.sicher = ziel[tendenz(best.tipp[0], best.tipp[1])];
  best.exaktChance = m[best.tipp[0]][best.tipp[1]];
  best.abstand = best.erw - (best.rangliste.find(x=>x.tipp.join(":")!==best.tipp.join(":"))?.erw ?? best.erw);
  return best;
}

function duellTipp(sp,r,rivale,rueckstand) {
  const p=sp.prognose,ziel=r.modus==="punkte"&&p.p_markt?p.p_markt:p.p;
  const m=passeAn(matrix(p.lam,p.mu,p.rho,10),ziel);
  let best=null;
  for(let a=0;a<=5;a++)for(let b=0;b<=5;b++){
    let gewinn=0,gleich=0,erw=0;
    for(let i=0;i<m.length;i++)for(let j=0;j<m.length;j++){
      const eigen=punkteFuer(a,b,i,j,r),geg=punkteFuer(...rivale,i,j,r),d=eigen-geg-rueckstand,w=m[i][j];
      if(d>0)gewinn+=w;else if(d===0)gleich+=w;
      erw+=w*eigen;
    }
    const score=gewinn+.5*gleich;
    if(!best||score>best.score+1e-12||Math.abs(score-best.score)<1e-12&&erw>best.erw)best={tipp:[a,b],gewinn,gleich,erw,score};
  }
  return best;
}

function dauerBis(ms) {
  const min = Math.round(ms / 60000);
  if (min < 60) return `${min} Min.`;
  const std = Math.floor(min / 60);
  if (std < 48) return `${std} Std. ${min % 60} Min.`;
  return `${Math.floor(std / 24)} Tagen ${std % 24} Std.`;
}

async function kopiere(text, knopf) {
  let ok = false;
  try { await navigator.clipboard.writeText(text); ok = true; } catch {
    const ta = document.createElement("textarea");
    ta.value = text; document.body.appendChild(ta); ta.select();
    try { ok = document.execCommand("copy"); } catch { /* egal */ }
    ta.remove();
  }
  const alt = knopf.textContent;
  knopf.textContent = ok ? "Kopiert ✓" : "Kopieren nicht möglich";
  setTimeout(() => { knopf.textContent = alt; }, 1800);
}

function bonusfragen(d) {
  const sim = ZUSTAND.liveSim[d.liga] || d.simulation;
  const karten = Object.entries(d.zonen).map(([zone, plaetze]) => {
    const anzahl = zone === "Meister" ? 1 : plaetze.length;
    const liste = Object.keys(sim).map((id) => [id, sim[id].zonen[zone] || 0]).sort((a, b) => b[1] - a[1]);
    const tipp = liste.slice(0, anzahl);
    return `<div class="card bonus"><div class="label">${esc(zone)}${anzahl > 1 ? ` <span class="muted">(${anzahl} Teams)</span>` : ""}</div>
      ${tipp.map(([id, w]) => `<div class="grund"><span class="teamzelle-klein">${logo(team(id))}<b>${esc(team(id).kurz)}</b></span><span class="wert">${pct(w, w < 0.1 ? 1 : 0)}</span></div>`).join("")}
</div>`;
  });
  karten.push(`<div class="card bonus" id="torjaeger"><div class="label">Torschützenkönig</div><div class="small muted">lädt …</div></div>`);
  return `<div class="bonus-grid">${karten.join("")}</div>`;
}

async function ladeTorjaeger(d) {
  const ziel = document.getElementById("torjaeger");
  if (!ziel) return;
  try {
    const liste = (ZUSTAND.torjaeger ||= {})[d.liga] ||= await ladeJson(`${API}/getgoalgetters/${d.liga}/${d.saison}`);
    const gespielt = Math.max(1, d.spiele.filter((s) => s.beendet).length / (Object.keys(d.teams).length / 2));
    const faktor = d.spieltage / gespielt;
    const top = liste.slice().sort((a, b) => b.goalCount - a.goalCount).slice(0, 3);
    if (!document.body.contains(ziel)) return;
    ziel.innerHTML = `<div class="label">Torschützenkönig</div>
      ${top.map((t) => `<div class="grund"><span><b>${esc(t.goalGetterName)}</b></span><span class="wert">${t.goalCount} Tore</span></div>`).join("")}
      <div class="small muted" style="margin-top:4px">Hochrechnung für ${esc(top[0]?.goalGetterName || "")}: ~${Math.round((top[0]?.goalCount || 0) * faktor)} Tore</div>`;
  } catch {
    ziel.innerHTML = `<div class="label">Torschützenkönig</div><div class="small muted">Torschützen gerade nicht abrufbar.</div>`;
  }
}

function zeichneTipprunde() {
  const d = daten();
  const r = ladeRegel();
  // Standard: erster Spieltag, in dem noch ein Spiel nicht angepfiffen ist
  const ersterOffener = Math.min(...d.spiele.filter((s) => s.prognose && new Date(s.anstoss) > Date.now()).map((s) => s.st), d.spieltage);
  const st = (ZUSTAND.tippSt ||= {})[d.liga] ?? ersterOffener;
  const spiele = d.spiele.filter((s) => s.st === st).sort((a, b) => a.anstoss.localeCompare(b.anstoss) || a.id - b.id);
  const offen = spiele.filter((s) => s.prognose && !s.beendet && !s.live && new Date(s.anstoss).getTime() > Date.now());
  const tipps = new Map(offen.map((s) => [s.id, besterTipp(s, r)]));
  const summe = [...tipps.values()].reduce((x, t) => x + t.erw, 0);
  const mitMarkt = [...tipps.values()].filter((t) => t.quelle === "Buchmacher").length;
  const naechster = offen.map((s) => new Date(s.anstoss).getTime()).filter((t) => t > Date.now()).sort((a, b) => a - b)[0];
  // Ohne Buchmacherquote rechnet der Tipp nur mit dem Modell. Im Rückwärtstest
  // (1./2. BL, 2023–2025) brachten Quoten rund 0,06 Kicktipp-Punkte mehr pro Spiel.
  const ohneQuote = (t) => r.modus === "punkte" && t.quelle !== "Buchmacher";
  const fehlend = [...tipps.values()].filter(ohneQuote).length;
  const quotenHinweis = !fehlend ? "" : `<div class="card quoten-hinweis"><b>${fehlend === offen.length ? "Noch keine Buchmacherquoten" : `Bei ${fehlend} von ${offen.length} Spielen fehlen noch Quoten`}</b> –
    ${fehlend === offen.length ? "die Tipps beruhen nur auf dem Rechenmodell" : "diese Tipps (grau) beruhen nur auf dem Rechenmodell"}. Mit Quoten gab es im Rückwärtstest rund 0,06 Punkte mehr pro Spiel.
    ${d.liga === "bl3" ? "Für die 3. Liga gibt es Quoten nur über The Odds API (Schlüssel <code>ODDS_API_KEY</code>)." : "Quoten erscheinen meist ein paar Tage vor dem Spieltag – <b>am besten kurz vor Tippschluss tippen</b>."}</div>`;

  const zeilen = offen.map((s) => {
    const t = tipps.get(s.id);
    return `<div class="tz-zeile" data-tip="${esc(`Heim ${pct(t.p[0])} · Remis ${pct(t.p[1])} · Gast ${pct(t.p[2])} (${t.quelle}) · im Schnitt ${zahl(t.erw, 2)} Punkte`)}">
      <span class="tz-zeit">${datum(s.anstoss)}</span>
      <span class="tz-paar"><span class="tz-team">${logo(team(s.heim))}${esc(team(s.heim).kurz)}</span><span class="muted">–</span><span class="tz-team">${logo(team(s.gast))}${esc(team(s.gast).kurz)}</span></span>
      <span class="tz-tipp${ohneQuote(t) ? " ohne-quote" : ""}"${ohneQuote(t) ? ' data-tip="noch ohne Buchmacherquote – nur Rechenmodell"' : ""}>${t.tipp[0]}:${t.tipp[1]}</span></div>`;
  }).join("");
  const schonGespielt = spiele.length - offen.length;

  const text = `${d.name} – ${st}. Spieltag\n` + offen.map((s) => `${team(s.heim).kurz} – ${team(s.gast).kurz} ${tipps.get(s.id).tipp.join(":")}`).join("\n");
  const vorlageOpt = Object.entries(REGEL_VORLAGEN).map(([k, v]) => `<option value="${k}" ${r.vorlage === k ? "selected" : ""}>${esc(v.name)}</option>`).join("") +
    `<option value="eigen" ${r.vorlage === "eigen" ? "selected" : ""}>Eigene Regel</option>`;
  const regelName = r.vorlage !== "eigen" && REGEL_VORLAGEN[r.vorlage] ? REGEL_VORLAGEN[r.vorlage].name : `Eigene (${r.exakt} / ${r.diff} / ${r.tendenz})`;

  inhalt.innerHTML = `
    <div class="spieltag-nav">
      <button class="icon-btn" data-st="${st - 1}" ${st <= 1 ? "disabled" : ""} aria-label="Vorheriger Spieltag">‹ ${st - 1 >= 1 ? st - 1 : ""}</button>
      <h2>${st}. Spieltag</h2>
      <button class="icon-btn" data-st="${st + 1}" ${st >= d.spieltage ? "disabled" : ""} aria-label="Nächster Spieltag">${st + 1 <= d.spieltage ? st + 1 : ""} ›</button>
    </div>
    ${offen.length ? `
    <div class="tz-kopf">
      <div><div class="tz-schluss">Tippschluss ${naechster ? `in ${dauerBis(naechster - Date.now())}` : ""}</div>
        <div class="small muted">${naechster ? `erster Anpfiff ${datum(new Date(naechster).toISOString())}` : ""}</div></div>
      <button class="knopf" id="tz-kopieren">Tipps kopieren</button>
    </div>
    ${quotenHinweis}
    <div class="card tz-liste">${zeilen}</div>
    <p class="small muted tz-fuss">${schonGespielt ? `${schonGespielt} ${schonGespielt === 1 ? "Spiel" : "Spiele"} schon angepfiffen, nicht aufgeführt. ` : ""}Erwartet: ${zahl(summe, 1)} Punkte.${r.modus === "punkte" && mitMarkt < offen.length ? ` Quoten bei ${mitMarkt} von ${offen.length} Spielen.` : ""}</p>`
    : `<div class="card leer">Alle Spiele dieses Spieltags sind schon angepfiffen.</div>`}

    <details class="mehr card regel"><summary>Tippstrategie & Punkteregel: <b>${esc(regelName)}</b> · ändern</summary>
      <div class="regel-inhalt">
        <div class="regel-zeile">
          <label>Strategie <select id="r-strategie">${[["punkte","Maximale erwartete Punkte"],["tendenz","Wahrscheinlichste Tendenz"],["exakt","Wahrscheinlichstes Ergebnis"]].map(([v,n])=>`<option value="${v}" ${(r.strategie||"punkte")===v?"selected":""}>${n}</option>`).join("")}</select></label>
          <label>Vorlage <select id="r-vorlage">${vorlageOpt}</select></label>
          <label>Exakt <input type="number" min="0" max="20" id="r-exakt" value="${r.exakt}"></label>
          <label>Tordifferenz <input type="number" min="0" max="20" id="r-diff" value="${r.diff}"></label>
          <label>Tendenz <input type="number" min="0" max="20" id="r-tendenz" value="${r.tendenz}"></label>
        </div>
        <label class="haken"><input type="checkbox" id="r-remis" ${r.remisDiff ? "checked" : ""}> Tordifferenz-Punkte auch bei Remis</label>
        <label class="haken"><input type="checkbox" id="r-modus" ${r.modus !== "anzeige" ? "checked" : ""}> Buchmacherquoten voll nutzen (bringt im Rückwärtstest die meisten Punkte)</label>
        <div class="small muted">Die Tipps werden für genau diese Regel berechnet. Die Einstellung bleibt in diesem Browser gespeichert. Archiv- und Rückwärtstestvergleiche verwenden die feste Standardregel 4/3/2 und Punkteoptimierung.</div>
      </div>
    </details>

    <details class="mehr card" id="duell-panel"><summary>Tipprunden-Duell (ein Spiel)</summary><div class="regel-inhalt"><p class="small muted">Berechnet eine hypothetische Chance, einen Rivalen nach dieser Partie zu überholen. Kein Zugriff auf Kicktipp-Konten und keine Vorhersage der gesamten Rangliste. Rivalentipp muss von dir eingegeben werden.</p><label>Partie <select id="duell-spiel">${offen.map(s=>`<option value="${s.id}">${esc(team(s.heim).kurz+" – "+team(s.gast).kurz)}</option>`).join("")}</select></label><div class="regel-zeile"><label>Rivalentipp Heim <input id="duell-h" type="number" min="0" max="10" value="2"></label><label>Gast <input id="duell-g" type="number" min="0" max="10" value="1"></label><label>Rückstand (negativ = Vorsprung) <input id="duell-d" type="number" min="-100" max="100" value="0"></label></div><button id="duell-rechnen" class="knopf" ${offen.length?"":"disabled"}>Duell berechnen</button><div id="duell-aus" role="status"></div></div></details>
    <details class="score-highlights" id="bonus-details" ${ZUSTAND.bonusOffen?"open":""}><summary>Bonusfragen zur Saison</summary><p class="small muted">Aus ${(d.simulationen || 10000).toLocaleString("de")} Simulationen</p>${bonusfragen(d)}</details>`;

  // Bedienung
  const neu = (aenderung) => {
    const r2 = { ...ladeRegel(), ...aenderung };
    // passt die Regel zu einer Vorlage, diese anzeigen
    const treffer = Object.entries(REGEL_VORLAGEN).find(([, v]) => v.exakt === r2.exakt && v.diff === r2.diff && v.tendenz === r2.tendenz && v.remisDiff === r2.remisDiff);
    if (aenderung.vorlage !== "eigen" || treffer) r2.vorlage = treffer ? treffer[0] : "eigen";
    speichereRegel(r2); ZUSTAND.regelOffen = true; zeichne();
  };
  $("#duell-rechnen")?.addEventListener("click",()=>{const s=offen.find(s=>s.id===+$("#duell-spiel").value);if(!s)return;const h=+$("#duell-h").value,g=+$("#duell-g").value,diff=+$("#duell-d").value;if(![h,g,diff].every(Number.isInteger)||h<0||h>10||g<0||g>10||Math.abs(diff)>100){$("#duell-aus").textContent="Bitte gültige ganze Zahlen eingeben.";return;}const x=duellTipp(s,r,[h,g],diff);$("#duell-aus").textContent=`Duelltipp ${x.tipp.join(":")} · vor Rivalen ${pct(x.gewinn,1)} · gleichauf ${pct(x.gleich,1)} · erwartete eigene Punkte ${zahl(x.erw,3)}. Gleichstand zählt in der Auswahl halb.`;});
  $("#r-strategie").addEventListener("change",e=>neu({strategie:e.target.value}));
  $("#r-vorlage").addEventListener("change", (e) => {
    const v = e.target.value;
    neu(v === "eigen" ? { vorlage: "eigen" } : { ...REGEL_VORLAGEN[v], vorlage: v });
  });
  [["#r-exakt", "exakt"], ["#r-diff", "diff"], ["#r-tendenz", "tendenz"]].forEach(([sel, feld]) => $(sel).addEventListener("change", (e) => {
    const w = Math.max(0, Math.min(20, Math.round(+e.target.value || 0)));
    neu({ [feld]: w, vorlage: "eigen" });
  }));
  $("#r-remis").addEventListener("change", (e) => neu({ remisDiff: e.target.checked, vorlage: "eigen" }));
  $("#r-modus").addEventListener("change", (e) => neu({ modus: e.target.checked ? "punkte" : "anzeige" }));
  const det = inhalt.querySelector("details.regel");
  if (ZUSTAND.regelOffen) det.open = true;
  det.addEventListener("toggle", () => { ZUSTAND.regelOffen = det.open; });
  inhalt.querySelectorAll("[data-st]").forEach((b) => b.addEventListener("click", () => { ZUSTAND.tippSt[d.liga] = +b.dataset.st; zeichne(); }));
  $("#tz-kopieren")?.addEventListener("click", (e) => kopiere(text, e.currentTarget));
  $("#bonus-details")?.addEventListener("toggle",e=>{if(e.currentTarget.isConnected) ZUSTAND.bonusOffen=e.currentTarget.open;});
  ladeTorjaeger(d);
}

function zeichne() {
  if (!daten()) return;
  const analyse=["teams","statistik","treffer"].includes(ZUSTAND.ansicht);
  const haupt=analyse?"analyse":ZUSTAND.ansicht==="match"?"spieltag":ZUSTAND.ansicht;
  document.querySelectorAll("#ligen button").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.l===ZUSTAND.liga)));
  document.querySelectorAll("#ansichten button[data-a]").forEach(b=>{if(b.dataset.a===haupt)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current");});
  $("#seiten-titel").textContent=ANSICHTEN[ZUSTAND.ansicht];
  $("#seiten-liga").textContent=daten().name;
  inhalt.dataset.ansicht=ZUSTAND.ansicht;
  ({spieltag:zeichneSpieltag,match:zeichneMatch,tipprunde:zeichneTipprunde,tabelle:zeichneTabelle,analyse:zeichneAnalyse,teams:zeichneTeams,treffer:zeichneTreffer,statistik:zeichneStatistik})[ZUSTAND.ansicht]();
  if(analyse){const b=document.createElement("button");b.className="score-back";b.textContent="‹ Analyse";b.addEventListener("click",()=>zeigeAnsicht("analyse"));inhalt.prepend(b);}
}

/* Hinweise (data-tip): am PC beim Drüberfahren, am Handy beim Antippen – überall gleich.
   Ein zentraler Handler für die ganze Seite, damit kein Tab vergessen werden kann. */
let tooltipsAktiv = false;
function bindeTooltips() {
  if (tooltipsAktiv) return;
  tooltipsAktiv = true;
  const tip = $("#tooltip");
  const zeige = (el) => {
    tip.textContent = el.dataset.tip; tip.style.display = "block";
    const r = el.getBoundingClientRect(), halb = tip.offsetWidth / 2;
    const x = Math.min(Math.max(r.left + r.width / 2, halb + 8), document.documentElement.clientWidth - halb - 8);
    tip.style.left = x + scrollX + "px"; tip.style.top = r.top + scrollY - 6 + "px";
  };
  const verstecke = () => { tip.style.display = "none"; };
  if (matchMedia("(hover: none)").matches) {
    document.addEventListener("click", (e) => {
      const el = e.target.closest("[data-tip]");
      if (!el) return verstecke();
      zeige(el); clearTimeout(tip._t); tip._t = setTimeout(verstecke, 5000);
    });
    addEventListener("scroll", verstecke, { passive: true });
    return;
  }
  document.addEventListener("mouseover", (e) => { const el = e.target.closest("[data-tip]"); if (el) zeige(el); });
  document.addEventListener("mouseout", (e) => {
    const el = e.target.closest("[data-tip]");
    if (el && !el.contains(e.relatedTarget)) verstecke();
  });
}

/* ---------- Start ---------- */
function speichereWahl() {
  try { localStorage.setItem("fp-wahl", JSON.stringify({ liga: ZUSTAND.liga, ansicht: ZUSTAND.ansicht==="match"?"spieltag":ZUSTAND.ansicht, layout: 3 })); } catch { /* egal */ }
}
async function wechsleLiga(liga) {
  if (!ZUSTAND.index?.ligen.some(l => l.id === liga)) return;
  const generation = ++ligaGeneration;
  ZUSTAND.liga = liga; ZUSTAND.team = null; if(ZUSTAND.ansicht==="match"){ZUSTAND.ansicht="spieltag";ZUSTAND.matchId=null;} speichereWahl();
  document.querySelectorAll("#ligen button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.l === liga)));
  if (!ZUSTAND.daten[liga]) {
    inhalt.innerHTML = '<div class="card leer" role="status">Liga wird geladen …</div>';
    try {
      const d = await ladeJson(`data/${liga}.json`);
      if (generation !== ligaGeneration) return;
      ZUSTAND.daten[liga] = d;
    } catch {
      if (generation !== ligaGeneration) return;
      inhalt.innerHTML = '<div class="card leer">Ligadaten nicht verfügbar.<br><button class="knopf" id="liga-neu">Erneut versuchen</button></div>';
      $("#liga-neu").addEventListener("click", () => wechsleLiga(liga));
      return;
    }
  }
  zeichne();
  liveAktualisieren();
}

/* Neue Prognosen sofort zeigen: beim Zurückkehren in die App, bei Netz und alle 5 Minuten
   prüfen, ob es einen neueren Stand gibt. Neue Programmversion -> Seite neu laden. */
const PRUEF_INTERVALL = 5 * 60_000;
let pruefLaeuft = false;
function setzeStand() {
  const alter = (Date.now()-new Date(ZUSTAND.index.stand).getTime())/3600000;
  const status = !navigator.onLine ? "Offline · " : alter > 3 ? "Daten älter als 3 h · " : "";
  $("#stand").textContent = `${status}Stand ${datum(ZUSTAND.index.stand)} · Saison ${ZUSTAND.index.saison}/${String((ZUSTAND.index.saison + 1) % 100).padStart(2, "0")}`;
}
function meldung(text) {
  const m = $("#meldung");
  if (!m) return;
  m.textContent = text; m.hidden = false;
  clearTimeout(m._t); m._t = setTimeout(() => { m.hidden = true; }, 4000);
}
async function pruefeNeuenStand() {
  if (document.hidden || pruefLaeuft || !ZUSTAND.index) return;
  pruefLaeuft = true;
  try {
    const neu = await ladeJson("data/index.json");
    if (neu.version && ZUSTAND.index.version && neu.version !== ZUSTAND.index.version) { location.reload(); return; }
    if (neu.stand === ZUSTAND.index.stand) return;
    const id = ZUSTAND.liga, generation = ligaGeneration;
    const [liga, treffer, backtest] = await Promise.all([
      ladeJson(`data/${id}.json`),
      ladeJson("data/trefferquote.json").catch(() => null),
      ladeJson("data/backtest.json").catch(() => null),
    ]);
    if (generation !== ligaGeneration || id !== ZUSTAND.liga) return;
    ZUSTAND.index = neu; ZUSTAND.daten = { [id]: liga }; ZUSTAND.liveSim = {};
    ZUSTAND.treffer = treffer; ZUSTAND.backtest = backtest;
    const y = scrollY;
    setzeStand(); zeichne(); scrollTo({ top: y });
    liveAktualisieren();
    meldung(`Aktualisiert · Stand ${datum(neu.stand)}`);
  } catch { /* offline: beim nächsten Mal */ } finally { pruefLaeuft = false; }
}

/* Als App auf den Startbildschirm: Android/PC mit einem Klick, iPhone mit kurzer Anleitung */
function installKnopf() {
  const knopf = $("#installieren"), hilfe = $("#install-hilfe");
  const istApp = matchMedia("(display-mode: standalone)").matches || navigator.standalone;
  if (istApp || !knopf) return;
  const ua = navigator.userAgent;
  const ios = /iphone|ipad|ipod/i.test(ua) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const android = /android/i.test(ua);
  let ereignis = null;
  const schritte = ios
    ? ["Unten (bzw. oben) auf das <b>Teilen-Symbol</b> tippen (Quadrat mit Pfeil nach oben)", "<b>„Zum Home-Bildschirm“</b> wählen (evtl. etwas nach unten wischen)", "Oben rechts <b>„Hinzufügen“</b> tippen"]
    : ["Im Browser oben rechts das <b>Menü ⋮</b> öffnen", "<b>„App installieren“</b> oder <b>„Zum Startbildschirm hinzufügen“</b> wählen", "Bestätigen"];
  hilfe.innerHTML = `<div class="schritt-titel">So kommt die App auf deinen ${ios || android ? "Startbildschirm" : "Computer"}:</div>
    <ol class="schritte">${schritte.map((s) => `<li>${s}</li>`).join("")}</ol>
    <div class="small muted">Danach startet die Prognose wie eine eigene App, aktualisiert sich selbst und zeigt ohne Internet den letzten Stand.</div>
    <button class="knopf" id="install-ok" style="margin-top:10px">Verstanden</button>`;
  $("#install-ok").addEventListener("click", () => { hilfe.hidden = true; });
  addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); ereignis = e; knopf.hidden = false; });
  addEventListener("appinstalled", () => { knopf.hidden = true; hilfe.hidden = true; });
  if (ios || android) knopf.hidden = false;
  knopf.addEventListener("click", async () => {
    if (ereignis) {
      ereignis.prompt();
      const wahl = await ereignis.userChoice;
      if (wahl.outcome === "accepted") knopf.hidden = true;
      ereignis = null;
      return;
    }
    hilfe.hidden = !hilfe.hidden;
  });
}

async function start() {
  bindeTooltips();
  installKnopf();
  // als App installierbar und offline nutzbar (zuletzt geladener Stand)
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
  // Hell/Dunkel
  try { const th = localStorage.getItem("fp-theme"); if (th) document.documentElement.dataset.theme = th; } catch { /* egal */ }
  $("#theme").addEventListener("click", () => {
    const dunkel = document.documentElement.dataset.theme
      ? document.documentElement.dataset.theme === "dark"
      : matchMedia("(prefers-color-scheme: dark)").matches;
    document.documentElement.dataset.theme = dunkel ? "light" : "dark";
    try { localStorage.setItem("fp-theme", document.documentElement.dataset.theme); } catch { /* egal */ }
  });
  try {
    ZUSTAND.index = await ladeJson("data/index.json");
  } catch (e) {
    inhalt.innerHTML = `<div class="card leer">Prognosedaten derzeit nicht verfügbar. Prüfe deine Verbindung.<br><button class="knopf" id="start-neu">Erneut laden</button></div>`;
    $("#start-neu").addEventListener("click", () => location.reload());
    return;
  }
  ladeJson("data/trefferquote.json").then((x) => { ZUSTAND.treffer = x; if (["treffer","analyse"].includes(ZUSTAND.ansicht)) zeichne(); }).catch(() => {});
  ladeJson("data/backtest.json").then((x) => { ZUSTAND.backtest = x; if (["treffer","analyse"].includes(ZUSTAND.ansicht)) zeichne(); }).catch(() => {});
  setzeStand();
  if (!Array.isArray(ZUSTAND.index.ligen)) { inhalt.textContent = "Ungültige Ligadaten."; return; }
  $("#ligen").innerHTML = ZUSTAND.index.ligen.map((l) => `<button data-l="${l.id}" aria-pressed="false">${esc(l.name)}</button>`).join("");
  $("#ligen").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) wechsleLiga(b.dataset.l); });
  $("#ansichten").addEventListener("click",e=>{const b=e.target.closest("button[data-a]");if(b)zeigeAnsicht(b.dataset.a);});
  $(".brand").addEventListener("click",e=>{e.preventDefault();zeigeAnsicht("spieltag");});
  document.addEventListener("keydown",e=>{if(e.key==="Escape"&&ZUSTAND.ansicht==="match")$("#match-zurueck")?.click();});
  let wahl = {};
  try { wahl = JSON.parse(localStorage.getItem("fp-wahl") || "{}"); } catch { /* egal */ }
  if (wahl?.layout===3 && Object.hasOwn(ANSICHTEN,wahl.ansicht) && wahl.ansicht!=="match") ZUSTAND.ansicht=wahl.ansicht;
  if (!ZUSTAND.index.ligen?.length) { inhalt.textContent = "Keine Ligen verfügbar."; return; }
  const liga = ZUSTAND.index.ligen.some((l) => l.id === wahl?.liga) ? wahl.liga : ZUSTAND.index.ligen[0].id;
  await wechsleLiga(liga);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { liveAktualisieren(); pruefeNeuenStand(); } });
  addEventListener("online", () => { setzeStand(); pruefeNeuenStand(); });
  addEventListener("offline", setzeStand);
  addEventListener("pageshow", (e) => { if (e.persisted) pruefeNeuenStand(); });
  setInterval(pruefeNeuenStand, PRUEF_INTERVALL);
}
start();
