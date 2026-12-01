// Page « Statistiques » : lit data/index.json puis le rapport choisi (data/<saison>/<periode>.json)
const $ = id => document.getElementById(id);
const PERIODES = ["mi", "2e", "total"];
const MOT_DE_PASSE_STATS = "ttsg";
let INDEX = null, RAPPORT = null, graphique = null;
let tri = { cle: "ratio", sens: -1 };

const nf = (x, nd = 1) => x == null ? "—" :
  x.toLocaleString("fr-BE", { minimumFractionDigits: nd, maximumFractionDigits: nd });
const signe = (x, nd = 1) => x == null ? "—" : (x > 0 ? "+" : "") + nf(x, nd);
const frDate = iso => iso.slice(8, 10) + "/" + iso.slice(5, 7) + "/" + iso.slice(0, 4);

function el(tag, attrs, ...enfants) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === "class") e.className = v; else e.setAttribute(k, v);
  }
  for (const c of enfants) if (c != null) e.append(c);
  return e;
}

/* ------------------------------------------------------------ navigation */
function lireHash() {
  const [s, p] = location.hash.slice(1).split("/");
  return { s, p };
}

function choisirDefaut(saison) {
  const dispo = INDEX.saisons[saison] || {};
  const figes = ["total", "2e", "mi"].filter(p => dispo[p] && !dispo[p].provisoire);
  return figes[0] || ["mi", "2e", "total"].find(p => dispo[p]) || null;
}

async function afficher(saison, periode) {
  const dispo = INDEX.saisons[saison] || {};
  $("saison").value = saison;
  for (const b of document.querySelectorAll(".onglets button")) {
    const p = b.dataset.p;
    b.disabled = !dispo[p];
    b.setAttribute("aria-selected", String(p === periode));
  }
  if (!periode || !dispo[periode]) { return vide(); }
  history.replaceState(null, "", `#${saison}/${periode}`);
  try {
    const r = await fetch(dispo[periode].fichier + "?v=" + dispo[periode].genere);
    if (!r.ok) throw new Error(r.status);
    RAPPORT = await r.json();
  } catch (e) {
    return vide("Le rapport n’a pas pu être chargé. Réessayez dans un instant.");
  }
  dessiner();
}

function vide(msg) {
  $("contenu").hidden = true;
  $("bandeau").replaceChildren();
  $("etat").textContent = "";
  $("bandeau").append(el("p", { class: "erreur" },
    msg || "Aucun rapport pour le moment. Le premier est généré automatiquement chaque lundi dès que la saison a commencé."));
}

/* ------------------------------------------------------------ affichage */
function dessiner() {
  const m = RAPPORT.meta;
  $("contenu").hidden = false;
  $("etat").textContent = `${m.label} ${m.saison} : matchs du ${frDate(m.du)} au ${frDate(m.au)}, ${m.nb_joueurs} joueurs avec au moins un match.`;
  $("bandeau").replaceChildren(el("p", { class: "bandeau" }, m.provisoire
    ? `Rapport provisoire : données arrêtées au ${frDate(m.genere)}. La version définitive sera publiée le ${frDate(m.publication)}.`
    : `Rapport définitif, publié le ${frDate(m.publication)}.`));
  prix(); courbe(); tableau();
}

function prix() {
  const zone = $("prix"); zone.replaceChildren();
  for (const p of Object.values(RAPPORT.prix)) {
    const g = p.top[0];
    const a = el("article", {}, el("h3", {}, p.titre));
    if (!g) {
      a.append(el("p", { class: "detail" }, "Pas assez de matchs pour désigner un gagnant."));
    } else {
      a.append(el("p", { class: "gagnant" }, g.nom), el("p", { class: "valeur" }, g.affichage),
               el("p", { class: "detail" }, g.detail));
      const ol = el("ol", {});
      for (const t of p.top) ol.append(el("li", {}, el("span", {}, t.nom), el("b", {}, t.affichage)));
      a.append(el("details", {}, el("summary", {}, "Voir le top 5"), ol));
    }
    a.append(el("p", { class: "regle" }, p.regle));
    zone.append(a);
  }
}

const METRIQUES = {
  ratio: { f: j => j.ratio * 100, label: "Ratio V/D (%)" },
  points_pris: { f: j => j.points_pris, label: "Points pris" },
  progression_pct: { f: j => j.progression_pct, label: "Progression (%)" },
  matchs: { f: j => j.matchs, label: "Matchs joués" },
};

function courbe() {
  const M = METRIQUES[$("metrique").value];
  const lignes = RAPPORT.joueurs.map(j => ({ nom: j.nom, v: M.f(j) })).filter(l => l.v != null)
    .sort((a, b) => b.v - a.v);
  $("zone").style.height = Math.max(300, lignes.length * 26 + 60) + "px";
  const css = getComputedStyle(document.documentElement);
  const bleu = css.getPropertyValue("--table").trim(), orange = css.getPropertyValue("--ball").trim();
  const texte = css.getPropertyValue("--ink").trim(), grille = css.getPropertyValue("--line").trim();
  if (graphique) graphique.destroy();
  graphique = new Chart($("graphique"), {
    type: "bar",
    data: { labels: lignes.map(l => l.nom),
            datasets: [{ label: M.label, data: lignes.map(l => l.v),
                         backgroundColor: lignes.map((l, i) => i === 0 ? orange : bleu) }] },
    options: { indexAxis: "y", maintainAspectRatio: false,
               plugins: { legend: { display: false } },
               scales: { x: { ticks: { color: texte }, grid: { color: grille } },
                         y: { ticks: { color: texte, autoSkip: false }, grid: { display: false } } } },
  });
}

const COLONNES = [
  { cle: "nom", titre: "Joueur", txt: true, v: j => j.nom },
  { cle: "classement", titre: "Cl.", txt: true, v: j => j.classement, rendu: j => el("span", { class: "cl" }, j.classement) },
  { cle: "matchs", titre: "Matchs", v: j => j.matchs },
  { cle: "V", titre: "V", v: j => j.V },
  { cle: "D", titre: "D", v: j => j.D },
  { cle: "ratio", titre: "Ratio", v: j => j.ratio, rendu: j => nf(j.ratio * 100, 0) + " %" },
  { cle: "points_pris", titre: "Points pris", v: j => j.points_pris, signe: true, rendu: j => signe(j.points_pris) },
  { cle: "progression_pct", titre: "Prog. %", v: j => j.progression_pct, signe: true, rendu: j => j.progression_pct == null ? "—" : signe(j.progression_pct) + " %" },
  { cle: "perf", titre: "Meilleure perf", v: j => j.meilleure_perf ? j.meilleure_perf.gain : null, rendu: j => j.meilleure_perf ? "+" + nf(j.meilleure_perf.gain, 0) : "—" },
  { cle: "adv", titre: "Adv. battu (pts)", v: j => j.meilleur_adv_battu ? j.meilleur_adv_battu.adv_pts : null, rendu: j => j.meilleur_adv_battu ? nf(j.meilleur_adv_battu.adv_pts, 0) : "—" },
];

function tableau() {
  const col = COLONNES.find(c => c.cle === tri.cle) || COLONNES[0];
  const q = $("filtre").value.trim().toLowerCase();
  const lignes = RAPPORT.joueurs.filter(j => j.nom.toLowerCase().includes(q)).sort((a, b) => {
    const x = col.v(a), y = col.v(b);
    if (x == null) return 1; if (y == null) return -1;
    return (typeof x === "string" ? x.localeCompare(y, "fr") : x - y) * tri.sens;
  });
  const t = $("table"); t.replaceChildren();
  const tr = el("tr", {});
  for (const c of COLONNES) {
    const th = el("th", { scope: "col", class: c.txt ? "txt" : "",
      "aria-sort": c.cle === tri.cle ? (tri.sens > 0 ? "ascending" : "descending") : "none" });
    const b = el("button", { type: "button" }, c.titre);
    b.addEventListener("click", () => {
      tri = { cle: c.cle, sens: tri.cle === c.cle ? -tri.sens : (c.txt ? 1 : -1) };
      tableau();
    });
    th.append(b); tr.append(th);
  }
  t.append(el("thead", {}, tr));
  const tb = el("tbody", {});
  for (const j of lignes) {
    const r = el("tr", {});
    for (const c of COLONNES) {
      const v = c.rendu ? c.rendu(j) : c.v(j);
      const cls = [c.txt ? "txt" : "", c.signe && j[c.cle] != null ? (j[c.cle] > 0 ? "pos" : j[c.cle] < 0 ? "neg" : "") : ""].join(" ").trim();
      r.append(el("td", cls ? { class: cls } : {}, typeof v === "number" ? String(v) : v));
    }
    tb.append(r);
  }
  t.append(tb);
}

/* ------------------------------------------------------------ démarrage */
async function init() {
  try {
    INDEX = await (await fetch("data/index.json?" + Date.now())).json();
  } catch (e) { return vide("Les données n’ont pas pu être chargées."); }
  const saisons = Object.keys(INDEX.saisons).sort().reverse();
  if (!saisons.length) return vide();
  for (const s of saisons) $("saison").append(el("option", { value: s }, s));

  const h = lireHash();
  const saison = saisons.includes(h.s) ? h.s : saisons[0];
  const periode = h.p && (INDEX.saisons[saison] || {})[h.p] ? h.p : choisirDefaut(saison);
  $("saison").addEventListener("change", e => afficher(e.target.value, choisirDefaut(e.target.value)));
  for (const b of document.querySelectorAll(".onglets button"))
    b.addEventListener("click", () => afficher($("saison").value, b.dataset.p));
  $("metrique").addEventListener("change", courbe);
  $("filtre").addEventListener("input", tableau);
  window.addEventListener("hashchange", () => {
    const x = lireHash();
    if (INDEX.saisons[x.s] && INDEX.saisons[x.s][x.p]) afficher(x.s, x.p);
  });
  afficher(saison, periode);
}
function initAcces() {
  const formulaire = $("form-acces-stats");
  const champ = $("mot-de-passe");
  const erreur = $("erreur-acces");

  champ.addEventListener("input", () => {
    erreur.hidden = true;
    champ.removeAttribute("aria-invalid");
  });
  formulaire.addEventListener("submit", e => {
    e.preventDefault();
    if (champ.value !== MOT_DE_PASSE_STATS) {
      erreur.hidden = false;
      champ.setAttribute("aria-invalid", "true");
      champ.focus();
      return;
    }
    $("verrou-stats").hidden = true;
    $("stats-protege").hidden = false;
    init();
  });
}
initAcces();
