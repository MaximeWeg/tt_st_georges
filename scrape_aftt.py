#!/usr/bin/env python3
"""
scrape_aftt.py — Rapports statistiques d'un club AFTT (mi-saison, 2e partie, total).

Principe
  1. La page club donne les licences ; chaque fiche joueur donne l'historique des
     matchs avec leur date et le gain de points de chaque match.
  2. Une période (mi-saison, 2e partie, total) = les matchs dont la date tombe dans
     la fenêtre définie dans config.json. Le calcul ne dépend donc pas du moment
     où l'AFTT ajoute les points au total.
  3. Un rapport est « provisoire » (réécrit à chaque lancement) jusqu'à sa date de
     publication ; ensuite il est figé et ne sera plus jamais modifié.

Utilisation
  python scrape_aftt.py                    # mode automatique (celui du workflow)
  python scrape_aftt.py --force            # régénère aussi les rapports figés
  python scrape_aftt.py --debug 122065     # affiche ce que le script lit sur une fiche
"""
import argparse
import json
import re
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config.json"
OUT = ROOT / "site" / "data"
BASE = "https://data.aftt.be"
HEADERS = {"User-Agent": "StatsClubAFTT/2.0 (statistiques internes du club)"}
PAUSE = 0.5  # secondes entre deux fiches, par politesse envers le serveur


# ---------------------------------------------------------------- réseau
def get(url, tries=3):
    for k in range(tries):
        try:
            r = requests.get(url, headers=HEADERS, timeout=30)
            r.raise_for_status()
            r.encoding = "utf-8"
            return r.text
        except requests.RequestException:
            if k == tries - 1:
                raise
            time.sleep(2 * (k + 1))


def get_licences(club):
    txt = get(f"{BASE}/ranking/clubs.php?indice={club}")
    return sorted(set(re.findall(r"licenceID=(\d+)", txt)))


# ---------------------------------------------------------------- lecture d'une fiche
def num(s):
    """'2 278,54' -> 2278.54 ; '+32,00' -> 32.0 ; '1961.56' -> 1961.56"""
    s = s.replace("\u202f", "").replace("\u00a0", "").replace(" ", "").replace(",", ".")
    return float(s)


def parse_fiche(licence, page):
    soup = BeautifulSoup(page, "html.parser")
    for t in soup(["script", "style"]):
        t.decompose()
    lines = [re.sub(r"\s+", " ", l).strip() for l in soup.get_text("\n").split("\n")]
    lines = [l for l in lines if l]
    flat = " ".join(lines)

    # nom et classement : ligne « 122065 - THOMAS BASTIN - B2 »
    nom, classement = licence, "?"
    for l in lines:
        if l.startswith(f"{licence} - "):
            parts = l.split(" - ")
            if len(parts) >= 3:
                nom = " - ".join(parts[1:-1]).title()
                classement = parts[-1]
                break

    pts = r"(\d[\d\s\u202f\u00a0]*,\d{2})"
    m = re.search(r"Points actuels\s*" + pts, flat)
    actuels = num(m.group(1)) if m else None
    m = re.search(r"Points de base\s*" + pts, flat)
    base = num(m.group(1)) if m else None

    # historique : « jj/mm/aaaa - code - lieu », « Total : +10 pts », puis pour chaque
    # match : adversaire, classement, score, points adversaire, gain
    journees, cur = [], None
    for i, l in enumerate(lines):
        d = re.match(r"^(\d{2})/(\d{2})/(\d{4}) - (.+)$", l)
        if d:
            cur = {"date": f"{d.group(3)}-{d.group(2)}-{d.group(1)}",
                   "lieu": d.group(4), "total": None, "matchs": []}
            journees.append(cur)
            continue
        if cur is None:
            continue
        t = re.match(r"^Total\s*:\s*([+-]?\d+(?:[.,]\d+)?)\s*pts", l)
        if t:
            cur["total"] = num(t.group(1))
            continue
        if re.fullmatch(r"\d-\d", l) and 2 <= i and i + 2 < len(lines):
            opp = re.fullmatch(r"(\d+(?:\.\d+)?) pts", lines[i + 1])
            gain = re.fullmatch(r"([+-]\d+(?:\.\d+)?) pts", lines[i + 2])
            if opp and gain:
                s1, s2 = map(int, l.split("-"))
                cur["matchs"].append({
                    "adv": lines[i - 2].title(), "adv_cl": lines[i - 1], "score": l,
                    "victoire": s1 > s2, "adv_pts": float(opp.group(1)),
                    "gain": float(gain.group(1))})

    # contrôle d'intégrité : somme des matchs = total de chaque journée
    avertissements = []
    for j in journees:
        somme = sum(x["gain"] for x in j["matchs"])
        if j["total"] is not None and abs(somme - j["total"]) > 0.5:
            avertissements.append(f"{j['date']}: matchs={somme:+.0f} ≠ total={j['total']:+.0f}")
    if actuels is not None and base is not None:
        tout = sum(x["gain"] for j in journees for x in j["matchs"])
        if abs(tout - (actuels - base)) > 1.5:
            avertissements.append(f"somme des gains {tout:+.0f} ≠ points actuels − base {actuels - base:+.1f}")

    return {"licence": licence, "nom": nom, "classement": classement,
            "points_actuels": actuels, "points_base": base,
            "journees": journees, "avertissements": avertissements}


# ---------------------------------------------------------------- statistiques d'une période
def stats_periode(p, du, au):
    """Statistiques d'un joueur sur les matchs datés entre du et au (ISO, inclus)."""
    dans = [(j, x) for j in p["journees"] if du <= j["date"] <= au for x in j["matchs"]]
    if not dans:
        return None
    v = sum(1 for _, x in dans if x["victoire"])
    d = len(dans) - v
    pris = sum(x["gain"] for _, x in dans)

    debut = None
    if p["points_base"] is not None:
        avant = sum(x["gain"] for j in p["journees"] if j["date"] < du for x in j["matchs"])
        debut = p["points_base"] + avant

    victoires = [(j, x) for j, x in dans if x["victoire"]]
    perf = adv = None
    if victoires:
        j, x = max(victoires, key=lambda t: (t[1]["gain"], t[1]["adv_pts"]))
        perf = {"gain": x["gain"], "score": x["score"], "adv": x["adv"], "adv_cl": x["adv_cl"],
                "adv_pts": x["adv_pts"], "date": j["date"]}
        j, x = max(victoires, key=lambda t: t[1]["adv_pts"])
        adv = {"adv_pts": x["adv_pts"], "score": x["score"], "adv": x["adv"],
               "adv_cl": x["adv_cl"], "gain": x["gain"], "date": j["date"]}

    par_jour = {}
    for j, x in dans:
        k = (j["date"], j["lieu"])
        par_jour[k] = par_jour.get(k, 0) + x["gain"]
    (jd, jl), jg = max(par_jour.items(), key=lambda t: t[1])

    serie = cour = 0  # l'ordre à l'intérieur d'une journée est approximatif
    for j in sorted({j["date"]: j for j, _ in dans}.values(), key=lambda j: j["date"]):
        for x in j["matchs"]:
            cour = cour + 1 if x["victoire"] else 0
            serie = max(serie, cour)

    return {
        "licence": p["licence"], "nom": p["nom"], "classement": p["classement"],
        "matchs": v + d, "V": v, "D": d, "ratio": round(v / (v + d), 3),
        "points_debut": round(debut, 1) if debut is not None else None,
        "points_pris": round(pris, 1),
        "progression_pct": round(pris / debut * 100, 1) if debut else None,
        "meilleure_perf": perf, "meilleur_adv_battu": adv,
        "meilleure_journee": {"gain": round(jg, 1), "date": jd, "lieu": jl},
        "serie_victoires": serie,
    }


# ---------------------------------------------------------------- prix
def fmt_date(iso):
    return f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"


def signe(x, nd=1):
    return f"{x:+.{nd}f}".replace(".", ",")


def top(joueurs, cle, valeur, affichage, detail, filtre=lambda j: True, n=5):
    pool = [j for j in joueurs if filtre(j) and cle(j) is not None]
    pool.sort(key=cle, reverse=True)
    return [{"licence": j["licence"], "nom": j["nom"], "valeur": valeur(j),
             "affichage": affichage(j), "detail": detail(j)} for j in pool[:n]]


def calcul_prix(joueurs, min_matchs):
    P = {}
    P["ratio"] = {
        "titre": "Meilleur ratio victoires / défaites",
        "regle": f"Minimum {min_matchs} matchs joués.",
        "top": top(joueurs, lambda j: (j["ratio"], j["V"]), lambda j: j["ratio"] * 100,
                   lambda j: f"{j['ratio'] * 100:.0f} %", lambda j: f"{j['V']} V – {j['D']} D",
                   filtre=lambda j: j["matchs"] >= min_matchs)}
    P["points_pris"] = {
        "titre": "Plus de points pris",
        "regle": "Somme des gains et des pertes de points sur la période.",
        "top": top(joueurs, lambda j: j["points_pris"], lambda j: j["points_pris"],
                   lambda j: signe(j["points_pris"]) + " pts",
                   lambda j: f"{j['points_debut']:.0f} → {j['points_debut'] + j['points_pris']:.0f}"
                   if j["points_debut"] is not None else "")}
    P["progression"] = {
        "titre": "Meilleure progression",
        "regle": "Points pris rapportés aux points de départ, minimum 5 matchs. Avantage les joueurs moins classés.",
        "top": top(joueurs, lambda j: j["progression_pct"], lambda j: j["progression_pct"],
                   lambda j: signe(j["progression_pct"]) + " %",
                   lambda j: f"{signe(j['points_pris'], 0)} pts · départ {j['points_debut']:.0f}",
                   filtre=lambda j: j["matchs"] >= 5)}
    P["perf"] = {
        "titre": "Meilleure perf",
        "regle": "Victoire qui a rapporté le plus de points sur un seul match.",
        "top": top(joueurs, lambda j: (j["meilleure_perf"]["gain"], j["meilleure_perf"]["adv_pts"])
                   if j["meilleure_perf"] else None,
                   lambda j: j["meilleure_perf"]["gain"],
                   lambda j: signe(j["meilleure_perf"]["gain"], 0) + " pts",
                   lambda j: f"{j['meilleure_perf']['score']} contre {j['meilleure_perf']['adv']} "
                             f"({j['meilleure_perf']['adv_cl']}, {j['meilleure_perf']['adv_pts']:.0f} pts)")}
    P["adversaire"] = {
        "titre": "Adversaire le mieux classé battu",
        "regle": "Plus haut total de points d'un adversaire battu.",
        "top": top(joueurs, lambda j: j["meilleur_adv_battu"]["adv_pts"] if j["meilleur_adv_battu"] else None,
                   lambda j: j["meilleur_adv_battu"]["adv_pts"],
                   lambda j: f"{j['meilleur_adv_battu']['adv_pts']:.0f} pts",
                   lambda j: f"{j['meilleur_adv_battu']['adv']} ({j['meilleur_adv_battu']['adv_cl']}), "
                             f"{j['meilleur_adv_battu']['score']}")}
    P["journee"] = {
        "titre": "Meilleure journée",
        "regle": "Plus gros gain de points sur une seule journée.",
        "top": top(joueurs, lambda j: j["meilleure_journee"]["gain"], lambda j: j["meilleure_journee"]["gain"],
                   lambda j: signe(j["meilleure_journee"]["gain"], 0) + " pts",
                   lambda j: f"{fmt_date(j['meilleure_journee']['date'])} · {j['meilleure_journee']['lieu']}")}
    P["serie"] = {
        "titre": "Plus longue série de victoires",
        "regle": "Victoires consécutives (ordre approximatif à l'intérieur d'une même journée).",
        "top": top(joueurs, lambda j: j["serie_victoires"], lambda j: j["serie_victoires"],
                   lambda j: f"{j['serie_victoires']} victoires", lambda j: f"{j['V']} V – {j['D']} D")}
    return P


# ---------------------------------------------------------------- programme
def charger(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def ecrire(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def maj_index():
    idx = {"genere": datetime.now(timezone.utc).isoformat(timespec="seconds"), "saisons": {}}
    for f in sorted(OUT.glob("*/*.json")):
        r = charger(f)
        if not r or "meta" not in r:
            continue
        m = r["meta"]
        idx["saisons"].setdefault(m["saison"], {})[m["periode"]] = {
            "label": m["label"], "fichier": f"data/{f.parent.name}/{f.name}",
            "provisoire": m["provisoire"], "du": m["du"], "au": m["au"],
            "publication": m["publication"], "genere": m["genere"], "joueurs": m["nb_joueurs"]}
    ecrire(OUT / "index.json", idx)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="régénère aussi les rapports figés")
    ap.add_argument("--saison", help="ne traiter que cette saison, ex. 2026-2027")
    ap.add_argument("--debug", metavar="LICENCE", help="affiche l'analyse d'une fiche et quitte")
    args = ap.parse_args()

    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    club = cfg["club"]

    if args.debug:
        f = parse_fiche(args.debug, get(f"{BASE}/tools/fiche.php?licenceID={args.debug}"))
        print(json.dumps(f, ensure_ascii=False, indent=1))
        return

    today = date.today()
    a_faire = []
    for saison, sc in cfg["saisons"].items():
        if args.saison and saison != args.saison:
            continue
        for pid, p in sc["periodes"].items():
            if date.fromisoformat(p["du"]) > today:
                continue  # période pas encore commencée
            ex = charger(OUT / saison / f"{pid}.json")
            if ex and not ex["meta"]["provisoire"] and not args.force:
                continue  # rapport figé : on n'y touche plus
            a_faire.append((saison, pid, p))

    if not a_faire:
        print("Rien à générer : tous les rapports disponibles sont figés.")
        maj_index()
        return

    licences = get_licences(club)
    if not licences:
        sys.exit("Aucune licence trouvée sur la page du club : mise en page AFTT modifiée ?")
    print(f"{len(licences)} licences trouvées pour {club}")

    fiches, echecs = [], []
    for lic in licences:
        try:
            f = parse_fiche(lic, get(f"{BASE}/tools/fiche.php?licenceID={lic}"))
            for w in f["avertissements"]:
                print(f"  ATTENTION {f['nom']} ({lic}) : {w}")
            fiches.append(f)
        except Exception as e:
            echecs.append(lic)
            print(f"  ERREUR {lic}: {e}")
        time.sleep(PAUSE)
    if len(echecs) > len(licences) * 0.1:
        sys.exit("Plus de 10 % des fiches en erreur : rien n'est écrit, pour ne pas publier de données fausses.")

    for saison, pid, p in a_faire:
        joueurs = [s for f in fiches if (s := stats_periode(f, p["du"], p["au"]))]
        provisoire = today < date.fromisoformat(p["publication"])
        rapport = {
            "meta": {"club": club, "club_nom": cfg.get("club_nom", club), "saison": saison, "periode": pid,
                     "label": p["label"], "du": p["du"], "au": p["au"], "publication": p["publication"],
                     "provisoire": provisoire, "genere": today.isoformat(),
                     "nb_joueurs": len(joueurs), "sans_match": len(fiches) - len(joueurs),
                     "fiches_en_erreur": echecs,
                     "avertissements": sum(len(f["avertissements"]) for f in fiches)},
            "prix": calcul_prix(joueurs, cfg.get("min_matchs_ratio", 8)) if joueurs else {},
            "joueurs": sorted(joueurs, key=lambda j: -j["ratio"]),
        }
        ecrire(OUT / saison / f"{pid}.json", rapport)
        print(f"{saison} / {pid}: {len(joueurs)} joueurs — {'PROVISOIRE' if provisoire else 'FIGÉ'}")
    maj_index()


if __name__ == "__main__":
    main()
