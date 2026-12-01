# Stats du club TT Saint-Georges (L193)

Un script récupère les fiches AFTT des joueurs du club, calcule les statistiques de trois périodes
(mi-saison, 2e partie, saison complète) et publie le résultat sur un site gratuit (GitHub Pages).

## Contenu

| Fichier | Rôle |
|---|---|
| `scrape_aftt.py` | Récupère les fiches, calcule les stats, écrit `site/data/…` |
| `config.json` | Dates de chaque période et de publication (à adapter chaque saison) |
| `site/index.html` | Page d’accueil du club (à compléter : comité, entraînements) |
| `site/stats.html`, `site/stats.js` | Page des statistiques (onglets, prix, graphique, tableau triable) |
| `site/style.css` | Style commun |
| `site/data/` | Rapports JSON générés |
| `.github/workflows/stats.yml` | Lance le script automatiquement et met le site en ligne |

## Mise en ligne (une seule fois)

1. Créez un dépôt GitHub (public) et envoyez-y tout le contenu de ce dossier, **y compris le dossier caché `.github`**.
2. Dans le dépôt : **Settings → Pages → Source : GitHub Actions**.
3. Dans la barre du dépôt, cliquez sur l’onglet **Actions** (pas **Settings → Actions**). Dans la colonne de gauche, ouvrez **Mise a jour des statistiques**, puis **Run workflow** en haut à droite.
4. Le site est à `https://<pseudo>.github.io/<dépôt>/`.

## Comment les rapports sont gérés

| Rapport | Matchs pris en compte | Devient définitif le |
|---|---|---|
| Mi-saison | du 01/07/2026 au 12/12/2026 | 01/01/2027 |
| 2e partie | du 13/12/2026 au 25/04/2027 | 01/05/2027 |
| Saison complète | du 01/07/2026 au 25/04/2027 | 01/05/2027 |

- Chaque lundi, le rapport de la période en cours est recalculé et marqué **provisoire**.
- À partir de sa date de publication, un rapport est **figé** : il est enregistré dans le dépôt
  (`site/data/<saison>/<période>.json`) et le script ne le modifie plus. Le rapport de mi-saison du 1er janvier est donc conservé.
- Le calcul se base sur la **date de chaque match**, pas sur le moment où l’AFTT met à jour le total.
- Pour régénérer un rapport figé (en cas d’erreur) : `python scrape_aftt.py --force`.

## Chaque nouvelle saison

Ajoutez un bloc dans `config.json` (par exemple `"2027-2028"`) avec les nouvelles dates. Les anciens rapports restent consultables via le menu « Saison ».
Lancez le script avant le 1er juillet pour clôturer la saison précédente : les fiches AFTT passent à la nouvelle saison à ce moment-là.

## Tester sur votre PC

```bash
pip install -r requirements.txt
python scrape_aftt.py --debug 122065     # vérifie ce que le script lit sur une fiche
python scrape_aftt.py                    # génère les rapports dans site/data
cd site && python -m http.server 8000    # puis ouvrez http://localhost:8000/stats.html
```

## Si l’AFTT change sa page

Le script vérifie que la somme des gains des matchs correspond au total de chaque journée et aux points actuels.
En cas d’écart, il affiche `ATTENTION` dans les logs. Si plus de 10 % des fiches échouent, il n’écrit rien pour ne pas publier de données fausses.

## Intégrer la page de stats à un autre site

Soit vous copiez `stats.html`, `stats.js`, `style.css` et le dossier `data` dans votre site, soit vous l’affichez dans un cadre :
`<iframe src="https://<pseudo>.github.io/<dépôt>/stats.html" style="width:100%;height:1600px;border:0"></iframe>`
