# Statistiques du TT Saint-Georges

Site statique et scripts de collecte qui récupèrent les fiches publiques de
l'AFTT, calculent les statistiques du club et publient les rapports avec GitHub
Pages. Les rapports distinguent les résultats des matchs de l'évolution des
points AFTT observée dans le temps.

## Fonctionnement

1. La page du club AFTT fournit les numéros de licence.
2. Le scraper récupère les fiches des joueurs : classement, points de base et
   actuels, dates de mise à jour, historique des points disponible et rencontres.
3. Les scripts produisent les rapports de période et, le 2 de chaque mois,
   archivent les données disponibles après la mise à jour AFTT du 1er.
4. Les fichiers JSON générés alimentent `site/stats.html`, un site sans serveur
   applicatif, déployé sur GitHub Pages.

La collecte utilise les pages publiques de
[data.aftt.be](https://data.aftt.be/). Les mises à jour AFTT peuvent être
retardées, incomplètes ou corrigées ultérieurement ; chaque rapport indique
quand les points et les classements ont été observés.

## Arborescence

```text
.
├── config/config.json
├── scripts/
│   ├── scrape_aftt.py
│   └── aftt_stats/
│       ├── cli.py
│       ├── constants.py
│       ├── fetching.py
│       ├── parsing.py
│       ├── reports.py
│       └── statistics.py
├── site/
│   ├── assets/{i18n.js,stats.js,style.css}
│   ├── data/
│   ├── committee.html
│   ├── index.html
│   └── stats.html
├── tests/test_scrape_aftt.py
├── requirements.txt
└── .github/workflows/
    ├── deploy.yml
    ├── monthly.yml
    └── stats.yml
```

| Fichier | Rôle |
|---|---|
| `config/config.json` | Club, minimum de matchs et périodes/publications des saisons |
| `scripts/aftt_stats/fetching.py` | Requêtes AFTT, reprise après erreurs et collecte des fiches |
| `scripts/aftt_stats/parsing.py` | Extraction des points, classements, historique et rencontres |
| `scripts/aftt_stats/statistics.py` | Statistiques de matchs et prix |
| `scripts/aftt_stats/cli.py` | Commandes, calculs de période, snapshots et rapports |
| `scripts/aftt_stats/reports.py` | Lecture/écriture JSON, protection des snapshots et index du site |
| `site/stats.html` | Sélecteurs de saison/période, tableau, graphique et export PDF |
| `site/assets/` | Styles, traductions et logique d'affichage |
| `site/data/<saison>/` | Rapports JSON et snapshots mensuels générés |
| `.github/workflows/monthly.yml` | Collecte mensuelle et publication le 2 |
| `.github/workflows/stats.yml` | Rafraîchissement manuel des rapports |
| `.github/workflows/deploy.yml` | Publication GitHub Pages |

## Installation et utilisation locale

Python 3.8 ou plus récent est nécessaire.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Générer les rapports :

```bash
python scripts/scrape_aftt.py
```

Commandes disponibles :

| Commande | Effet |
|---|---|
| `python scripts/scrape_aftt.py --help` | Affiche l'aide |
| `python scripts/scrape_aftt.py --debug 118659` | Analyse une fiche AFTT sans écrire de rapport |
| `python scripts/scrape_aftt.py --season 2026-2027` | Traite uniquement cette saison |
| `python scripts/scrape_aftt.py --force` | Régénère aussi les rapports finalisés ; ne remplace pas les snapshots |
| `python scripts/scrape_aftt.py --monthly` | Génère les rapports mensuels jusqu'au mois précédent ; le snapshot live n'est pris que le 2 |
| `python scripts/scrape_aftt.py --monthly --month 2026-09` | Génère/reconstruit le rapport et le snapshot de ce mois |
| `python scripts/scrape_aftt.py --monthly --month 2026-09 --force-snapshot` | Remplace le snapshot seulement le 2, pour le mois précédent |

Le rapport mensuel demandé doit appartenir à une saison configurée et être
terminé. Les snapshots live sont créés uniquement le 2, après vérification que
toutes les fiches du club affichent les points actualisés le 1er. Un profil
manquant ou périmé arrête la création du snapshot. Les snapshots existants sont
conservés lors des exécutions ordinaires ; `--force-snapshot` est réservé à la
correction explicite du snapshot live autorisé.

Pour prévisualiser le site :

```bash
python -m http.server 8000 --directory site
```

Ouvrir ensuite `http://localhost:8000/stats.html`. Exécuter les tests :

```bash
python -m unittest discover -s tests -v
```

## Points, matchs et classement

Les rapports ne confondent pas ces mesures :

- **Variation totale AFTT (`points_taken`)** : différence entre les points AFTT
  aux dates de début et de fin de la période, depuis l'historique daté ou les
  snapshots disponibles. Pour le rapport de première moitié et le total de
  saison, le point de départ est le relevé de base du 1er juillet ; les rapports
  mensuels gardent leur variation mensuelle.
- **Deltas des points de match (`match_points_delta`)** : somme des valeurs
  affichées par AFTT pour les rencontres de la période.
- **Écart AFTT / matchs (`points_reconciliation_delta`)** : variation totale
  AFTT moins la somme des deltas de match. Un écart peut signaler une dérive,
  une correction ou une information AFTT qui n'est pas réconciliée par les
  seules rencontres.
- **Progression (%)** : variation AFTT rapportée aux points observés au début
  de la période, lorsque ces points sont disponibles.

Les points sont comparés entre relevés datés, pas déduits du classement actuel.
Thomas Philippou a commencé la saison 2026-2027 classé E4 avec 380 points. Avant
le reclassement du 15/12/2026, son total au 01/12 était de 773,82, soit une
progression cumulée de 393,82 points. Après le reclassement E4 → D6, l'AFTT a
recalculé rétroactivement sa base à 730 points et son total à 734,20. Ces valeurs
post-reset ne remplacent pas le relevé historique du 01/12.

Ces données manuelles sont enregistrées dans `manual_point_corrections` de
`config/config.json`, avec la date du reset et les valeurs AFTT recalculées
conservées pour comparaison. Comme l'AFTT a aussi recalculé les points des
rencontres passées et que leurs anciennes valeurs ne sont pas disponibles, les
deltas de match de Thomas sont masqués pour les périodes touchées. Les rapports
mensuels dont le relevé historique a été écrasé affichent les points comme
indisponibles plutôt que de présenter une estimation comme un fait. Pour les
périodes après le reset, la progression de saison repart du gain confirmé au
01/12 et ajoute les variations AFTT depuis le nouveau total de départ. Si l'AFTT
corrige son historique, supprimer ou réviser l'entrée manuelle afin de ne pas
appliquer deux fois la correction.

Les classements sont ceux réellement observés sur les fiches au moment du
snapshot. Le règlement AFTT 2026-2027 décrit les coefficients et l'équivalence
de points de rencontre, mais ne publie pas de table fixe convertissant un total
de points en classement. La fiche de joueur et la calculette AFTT ne fournissent
pas non plus cette correspondance. Le projet ne fabrique donc pas de classement
historique à partir des points : il reste inconnu tant qu'aucun snapshot daté ne
l'établit.
Une hausse ou une baisse entre snapshots représente une tendance observée, pas
une décision officielle de montée/descente. Les bonus et décisions de fin de
saison ne sont pas simulés ; consulter le
[règlement AFTT](https://data.aftt.be/media/documents/reglement-classement-numerique-2026-2027.pdf)
pour les règles officielles.

Les matchs sont attribués à leur date de rencontre. La date de mise à jour des
points AFTT est affichée séparément de la date d'observation du classement. Un
résultat à zéro point reste un match pour les victoires, défaites et ratios.

## Snapshots et historique

Le workflow `.github/workflows/monthly.yml` est planifié le 2 de chaque mois à
06:00 UTC, après la mise à jour AFTT du 1er. Il vérifie la date d'actualisation
sur chaque fiche avant d'écrire. Un snapshot live est enregistré dans
`site/data/<saison>/snapshots/YYYY-MM.json` et contient :

- les métadonnées de saison, mois, capture, actualisation AFTT et provenance ;
- une entrée pour chaque joueur, avec points/classement observés et fiche
  structurée disponible : historique de points, rencontres, avertissements et
  autres champs parsés.

Pour un mois historique sans archive, `--monthly --month YYYY-MM` reconstruit un
snapshot lorsque les sources le permettent. Les points datés AFTT sont
prioritaires ; à défaut, le script remonte depuis un point connu en soustrayant
les deltas de rencontre, et marque cette valeur comme estimée. Les rencontres
ne permettent pas toujours de retrouver les ajustements AFTT non liés à un
match. Les profils historiques reconstruits ne sont donc pas équivalents à une
capture effectuée le jour même. Un classement historique sans observation reste
vide, faute de seuil officiel vérifiable.

Les snapshots historiques reconstruits sont eux aussi conservés et ne sont pas
remplacés silencieusement. La valeur `points_source` par joueur et la provenance
du snapshot permettent de distinguer les points AFTT observés des points
reconstitués. Le snapshot du mois précédent sert de comparaison lorsque présent.
Les corrections ponctuelles de classement ou de points doivent être consignées
dans `manual_point_corrections` avec des observations datées et leur provenance ;
ne pas remplacer silencieusement les valeurs AFTT brutes du profil archivé.

## Rapports et configuration des saisons

Les saisons et dates sont définies dans `config/config.json`. Une saison
contient des périodes avec `label`, `from`, `to` et `publication`, au format
`YYYY-MM-DD`. Pour 2026-2027 :

- première partie : matchs du 1er septembre au 20 décembre, publication prévue
  le 2 janvier ;
- deuxième partie : matchs du 1er janvier au 25 avril, publication prévue le
  2 mai ;
- saison complète : du 1er septembre au 25 avril, publication prévue le 2 mai.

Avant la date de publication, le rapport est provisoire et recalculé. À partir
de la publication, il est conservé tel quel, sauf `--force`. Les rencontres
prises en compte s'arrêtent au dernier jour pour lequel les points AFTT sont
considérés actualisés. Les rapports sont écrits dans
`site/data/<saison>/<période>.json`. `site/data/index.json` indexe les périodes
disponibles pour le site.

Pour ajouter une saison, ajouter ses périodes à `config/config.json`. Les
anciennes saisons et leurs rapports restent accessibles dans le sélecteur.

## Interface et export

La page de statistiques est traduite en français, anglais et néerlandais, avec
une traduction allemande. Le tableau permet de rechercher un joueur, trier les
colonnes et choisir celles à afficher. Il s'ouvre en vue compacte ; la sélection
est mémorisée dans le navigateur et reste indépendante des colonnes choisies
pour l'export.

L'export prépare un tableau imprimable et utilise la fonction d'impression du
navigateur, qui permet d'enregistrer un PDF. Les joueurs et statistiques inclus
sont choisis séparément.

La page utilise actuellement un contrôle d'accès côté navigateur. Comme le site
est statique, ce contrôle n'est pas une authentification sécurisée et ne doit
pas protéger des données confidentielles.

## Publication GitHub Pages

1. Pousser le dépôt sur GitHub, avec le dossier `.github`.
2. Dans **Settings → Pages**, sélectionner **GitHub Actions** comme source.
3. Lancer l'action **Update monthly AFTT statistics** pour la collecte initiale
   ou attendre son exécution mensuelle.

L'action mensuelle collecte les profils, génère les rapports/snapshots, commit
les fichiers JSON modifiés et publie le site. L'action **Refresh settled
statistics manually** régénère les rapports sans créer de snapshot live.
L'action de déploiement seule publie un changement du site poussé sur `main`
uniquement si le message du commit contient `[deploy]`.

## Validation et dépannage

- **Aucun rapport** : vérifier les dates et identifiants de période dans
  `config/config.json`, puis ouvrir `site/data/index.json`.
- **Snapshot non créé le 2** : toutes les fiches doivent annoncer la mise à jour
  AFTT du 1er et la collecte doit couvrir tous les joueurs.
- **Points AFTT différents des deltas des matchs** : consulter
  `points_reconciliation_delta` et les avertissements du scraper ; ne pas
  remplacer l'un par l'autre.
- **Collecte incomplète** : les réponses HTTP 429/503 sont réessayées, en
  respectant `Retry-After` si fourni. Plus de 10 % de fiches illisibles arrête
  l'écriture des rapports pour éviter une publication partielle.
- **Changement de structure AFTT** : lancer `python scripts/scrape_aftt.py
  --debug <licence>` et adapter les tests de parsing avant de republier.
- **Pas de classement historique** : le classement doit avoir été observé dans
  un snapshot ; les points seuls ne suffisent pas sans seuils officiels.

La collecte des profils est séquentielle et inclut une pause pour limiter les
requêtes vers AFTT.
