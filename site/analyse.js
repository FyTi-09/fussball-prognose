"use strict";

function analyseTabelle(kopf, zeilen) {
  return `<div class="tabelle-wrap"><table class="t"><thead><tr>${kopf.map(x=>`<th>${esc(String(x))}</th>`).join("")}</tr></thead>
    <tbody>${zeilen.map(row=>`<tr>${row.map(x=>`<td>${esc(String(x))}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

function spielAnalyse(sp) {
  const p = sp.prognose;
  const reihen = (sp.verlauf || []).map(x=>[x.stunden ? x.stunden+" h" : "Lauf", datum(x.zeit), ...x.p.map(v=>pct(v,1))]);
  let html = "<div><h4>Prognoseverlauf & Datenabdeckung</h4>";
  if (p) {
    const kriterien = [
      ["Modell", p.p_modell], ["Markt", p.p_markt],
      ["Beide Startelfen", sp.aufstellung?.teams?.heim && sp.aufstellung.teams.gast],
      ["Archivstand", reihen.length]
    ];
    html += `<p><b>${25*kriterien.filter(x=>x[1]).length} % Datenabdeckung</b> · je 25 Punkte für verfügbare Daten. Keine Trefferwahrscheinlichkeit.</p>
      <p>${kriterien.map(([name,ok])=>(ok?"✓ ":"– ")+name).join(" · ")}</p>`;
    if (p.p_modell && p.p_markt) {
      const delta = Math.max(...p.p_modell.map((v,i)=>Math.abs(v-p.p_markt[i])));
      html += `<p>Größte Abweichung zwischen Markt und Modell · ${zahl(100*delta,1)} Prozentpunkte</p>`;
    }
  }
  return html + (reihen.length ? analyseTabelle(["Stichtag","Erfasst","Heim","Remis","Gast"],reihen)
    : "Noch keine archivierten Prognosen.") + "</div>";
}

customElements.define("team-duell", class extends HTMLElement {
  connectedCallback() {
    const d = daten();
    const ids = Object.keys(d.teams).sort((a,b)=>d.teams[a].kurz.localeCompare(d.teams[b].kurz,"de"));
    this.innerHTML = `<details class="mehr card"><summary>Mannschaften vergleichen</summary>
      <div class="mehr-inhalt">${[0,1].map(i=>`<select aria-label="Verein ${i+1}">${ids.map((id,j)=>
        `<option value="${Number(id)}" ${i===j?"selected":""}>${esc(d.teams[id].kurz)}</option>`).join("")}</select>`).join("")}
      <div aria-live="polite"></div><p class="small muted">xG und xGA · letzte 365 Tage, Halbwertszeit 120 Tage. Quellen 11footy (CC BY-NC 4.0) und verfügbare Endwerte von API-Football. Fehlende Werte erscheinen als Strich.</p></div></details>`;
    this.onchange = () => {
      const paar = Array.from(this.querySelectorAll("select"), el=>Number(el.value));
      const teams = paar.map(id=>d.teams[id]);
      const zeile = (name,fn)=>[name,...teams.map(fn)];
      this.querySelector("[aria-live]").innerHTML = paar[0]===paar[1] ? "Bitte zwei verschiedene Teams wählen." :
        analyseTabelle(["Merkmal",...teams.map(t=>t.kurz)],[
          zeile("Elo",t=>Math.round(t.elo)),
          zeile("Form",t=>t.elo_verlauf.slice(-5).map(v=>v.e).join(" ")||"–"),
          zeile("xG pro Spiel",t=>t.chancen ? zahl(t.chancen.xg,2) : "–"),
          zeile("xGA pro Spiel",t=>t.chancen ? zahl(t.chancen.xga,2) : "–"),
          zeile("Spiele mit xG",t=>t.chancen?.n || "–"),
          zeile("Angriff",t=>zahl(t.angriff,2)),
          zeile("Abwehr",t=>zahl(t.abwehr,2)),
          zeile("Gemeldete Ausfälle",t=>t.ausfaelle?.length||"–"),
          zeile("Restspiele",(_,i)=>d.spiele.filter(s=>!s.beendet && [s.heim,s.gast].includes(paar[i])).length)
        ]);
    };
    this.onchange();
  }
});

customElements.define("liga-rechner", class extends HTMLElement {
  connectedCallback() {
    const d = daten();
    const offen = d.spiele.filter(s=>!s.beendet && !s.live && !s.erg);
    if (!offen.length) return;
    this.innerHTML = `<details class="mehr card"><summary>Saison-Simulator</summary><form class="mehr-inhalt">
      <p>Lege ein oder mehrere Ergebnisse fest. Die übrigen Spiele werden 10.000-mal simuliert.</p>
      <select aria-label="Spiel">${offen.map((s,i)=>`<option value="${i}">${s.st}. · ${esc(team(s.heim).kurz)} – ${esc(team(s.gast).kurz)}</option>`).join("")}</select>
      ${["Heim","Gast"].map((x,i)=>`<input type="number" aria-label="Tore ${x}" min="0" max="30" required value="${1-i}">`).join(" : ")}
      <button>Ergebnis übernehmen</button> <button type="reset">Zurücksetzen</button>
      <div aria-live="polite"></div></form></details>`;
    const form = this.querySelector("form"), out = form.querySelector("div");
    const fix = new Map();
    let lauf = 0;
    form.onreset = () => { lauf++; fix.clear(); out.textContent = ""; };
    form.onsubmit = async ev => {
      ev.preventDefault();
      const spiel = offen[form.querySelector("select").value];
      fix.set(spiel, Array.from(form.querySelectorAll("input"), el=>el.valueAsNumber));
      const nr = ++lauf;
      const liste = [...fix].map(([s,r])=>`${team(s.heim).kurz} ${r.join(":")} ${team(s.gast).kurz}`).join(" · ");
      out.textContent = liste + " …";
      try {
        const spiele = d.spiele.map(s=>fix.has(s) ? {...s, beendet:true, erg:fix.get(s)} : s);
        const sim = await simuliereAsynchron({...d, spiele});
        if (!this.isConnected || nr!==lauf) return;
        const rows = Object.keys(sim).sort((a,b)=>sim[a].platz_schnitt-sim[b].platz_schnitt)
          .map(id=>[d.teams[id].kurz,zahl(sim[id].platz_schnitt,2),zahl(sim[id].punkte_schnitt,1),zahl(d.simulation[id].punkte_schnitt,1)]);
        out.innerHTML = `<p>${esc(liste)}</p>`+analyseTabelle(["Team","Ø Platz","Ø Punkte","Ø Punkte veröffentlicht"],rows);
      } catch {
        if (nr===lauf) out.textContent = "Simulation fehlgeschlagen. Bitte die Spieldaten prüfen.";
      }
    };
  }
});

function liveVersuch(sp, live) {
  const b = frischerStand(sp);
  const extra = Number.isInteger(b?.extra) && b.extra>0 ? b.extra : 0;
  const minute = live.minute + (b?.status==="2H" ? extra : 0);
  const rest = live.minute >= 90 ? "" : Math.round(90-live.minute);
  const feld = (name,key,value,max,step=1)=>`<label>${name} <input name="${key}" type="number" step="${step}" min="0" max="${max}" value="${value??""}" ${key.startsWith("x")?"":"required"}></label>`;
  return `<form class="live-test" data-match="${Number(sp.id)}">
    <strong>Experiment · eigene Annahmen</strong>
    <p>Gemeldete Zusatzminuten · ${extra||"–"}. Restzeit inklusive Nachspielzeit selbst wählen. Fehlende Karten starten bei 0. Leere xG-Felder bleiben unberücksichtigt.</p>
    ${feld("Gespielt","minute",Math.round(minute),150)} ${feld("Restminuten","rest",rest,100)}
    ${["Heim","Gast"].map((name,i)=>`<fieldset><legend>${name}</legend>
      ${feld("Rot","rot"+i,live.rot?.[i?"gast":"heim"]??0,5)}
      ${feld("xG","x"+i,b?.xg?.[i],30,.01)}
      ${feld("Angriffstempo (%)","tempo"+i,100,200)}</fieldset>`).join("")}
    <p>Je Platzverweis sinkt die eigene Torrate im Versuch um 25 %. xG wird mit dem Vorabwert einer vollen Partie geglättet. Diese Annahmen sind ungeprüft.</p>
    <button>Chancen berechnen</button><output aria-live="polite"></output></form>`;
}

document.addEventListener("submit", ev=>{
  const form = ev.target;
  if (!form.matches(".live-test")) return;
  ev.preventDefault();
  const sp = daten().spiele.find(s=>String(s.id)===form.dataset.match);
  if (!sp?.live) return;
  const n = key=>form.elements.namedItem(key).valueAsNumber;
  const paar = key=>[n(key+"0"),n(key+"1")];
  const x = paar("x");
  const out = form.querySelector("output");
  if (x.filter(Number.isFinite).length===1) {
    out.textContent = "Bitte beide xG-Werte eingeben oder beide leer lassen.";
    return;
  }
  const p = liveSzenario(sp.prognose,sp.erg,n("minute"),n("rest"),paar("rot"),
    x.every(Number.isFinite)?x:null,paar("tempo").map(v=>v/100));
  out.textContent = ["Heim","Remis","Gast"].map((name,i)=>name+" "+pct(p[i],1)).join(" · ");
});

function paarvergleich(gruppen) {
  const namen = {modell:"Rechenmodell",markt:"Markt",ki:"KI"};
  const rows = Object.entries(gruppen || {}).filter(([,v])=>v.n).map(([name,v])=>[
    namen[name], v.n, zahl(v.referenz.punkte_schnitt,3), zahl(v.kandidat.punkte_schnitt,3),
    zahl(v.delta_punkte,3), v.intervall95_deskriptiv?.map(x=>zahl(x,3)).join(" bis ") || "–"
  ]);
  if (!rows.length) return '<p class="hinweis">Noch keine gepaarten Vergleichsdaten.</p>';
  return `<div class="card"><p class="hinweis">Jede Zeile vergleicht dieselben Partien. Positive Differenzen sprechen für die Alternative. Die 95%-Intervalle sind beschreibend.</p>
    ${analyseTabelle(["Alternative","Spiele","Dein Tipp Ø","Alternative Ø","Δ Punkte","95%-Intervall"],rows)}</div>`;
}

function chancenLabor(test) {
  if (!test?.chancen_v1?.n) return "";
  const rows = [["xG 120",test.xg120],["Gegnerbereinigt",test.chancen_v1]]
    .map(([name,v])=>[name,v.n,zahl(v.punkte_schnitt,3),pct(v.exakt,1),zahl(v.brier,4),zahl(v.logloss,4)]);
  return `<details><summary>xG und Gegnerstärke</summary>
    <p>Identische Spiele, Stichtag 24 Stunden vor der ersten Partie des Wochenblocks. Historische xG können nachträglich erfasst worden sein.</p>
    ${test.delta95 ? `<p>Δ Punkte pro Spiel · 95%-Intervall über ${test.wochen} Wochenblöcke von ${test.delta95.map(x=>zahl(x,3)).join(" bis ")}.</p>` : ""}
    ${analyseTabelle(["Modell","n","Ø Punkte","Exakt","Brier","Log-Loss"],rows)}</details>`;
}

function marktZeiten(test) {
  if (!test) return "";
  const rows = [72,24,6,1].map(h=>{
    const v = test.vergleich[h];
    return [h+" h", test.abdeckung[h], v.n ? zahl(v.punkte_schnitt,3) : "–",
      v.n ? zahl(v.logloss,4) : "–"];
  });
  return `<details><summary>Marktvergleich mit Abrufzeit · ${test.n} vollständige Spiele</summary>
    <p>Abdeckung zählt alle belegten Abrufe je Stichtag. Punkte und Log-Loss berücksichtigen nur Spiele mit allen vier Ständen.</p>
    ${analyseTabelle(["Stichtag","Abdeckung","Ø Punkte","Log-Loss"],rows)}</details>`;
}

function pruefstand(q, bt, liga) {
  const x = bt?.exaktvergleich?.[liga];
  const status = bt?.weitere_ml?.status || {};
  const fehlt = ["catboost","xgboost","ensemble_50_50"].filter(k=>status[k]!=="historisch_getestet");
  const markt = q?.naechste72 ? `${q.markt72} von ${q.naechste72} Spielen mit Marktquoten` : "Keine angesetzten Partien";
  return `<details><summary>Datenprüfung und exakte Ergebnisse</summary>
    ${q?.naechste72!=null ? `<p>Nächste 72 Stunden · ${markt}</p>
    <p>xG in dieser Saison · ${q.xg} von ${q.gespielt} abgeschlossenen Partien</p>` : ""}
    <p>${fehlt.length ? "Noch kein vollständiger Test für "+fehlt.map(esc).join(", ") : "CatBoost, XGBoost und Ensemble historisch getestet"}</p>
    ${x ? `<p>Häufigster Spielstand auf ${x.n} Testspielen. Gewicht des dynamischen Modells aus ${x.training} früheren Partien · ${pct(x.gewicht)}. Kleinerer Log-Loss ist besser.</p>
    ${analyseTabelle(["Ergebnismodell","Exakt","Log-Loss"],[["Basis",x.basis],["Mischung",x.mischung]].map(([name,v])=>[name,pct(v.treffer/x.n,2),zahl(v.logloss,4)]))}` : ""}
    <p>Der Vergleich bewertet die gesamte Torverteilung. Die offiziellen Tipps bleiben unverändert.</p></details>`;
}
