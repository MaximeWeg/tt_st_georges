# TT Saint-Georges Club Statistics (L193)

This project retrieves player profiles from the AFTT data site, calculates
club statistics, and publishes them as a static website. Season and reporting
period dates are configured in `config/config.json`.

## Project structure

```text
.
├── config/
│   └── config.json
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
│   ├── assets/
│   │   ├── i18n.js
│   │   ├── stats.js
│   │   └── style.css
│   ├── data/
│   ├── committee.html
│   ├── index.html
│   └── stats.html
├── tests/
│   └── test_scrape_aftt.py
├── requirements.txt
└── .github/workflows/
    ├── stats.yml
    └── monthly.yml
```

| File | Purpose |
|---|---|
| `scripts/scrape_aftt.py` | Supported command-line entry point for generating reports |
| `scripts/aftt_stats/` | Modules for fetching, parsing, statistics, report generation, and CLI workflow |
| `config/config.json` | Defines period dates and publication dates for each season |
| `site/index.html` | Club home page |
| `site/committee.html` | Committee member page |
| `site/stats.html` | Statistics page with tabs, awards, chart, and sortable table |
| `site/assets/` | Shared styles and JavaScript, including translations |
| `site/data/` | Generated JSON reports |
| `.github/workflows/stats.yml` | Retrieves weekly results on Tuesdays |
| `.github/workflows/monthly.yml` | Archives monthly points and rankings on the 2nd |
| `.github/workflows/deploy.yml` | Deploys the site or is called by either reporting workflow |
| `tests/` | Focused tests for scraper parsing, statistics, and fetching |

## Run locally

Use Python 3.8 or newer. From the repository root, create an environment and
install the dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Generate reports with the same command used by GitHub Actions:

```bash
python scripts/scrape_aftt.py
```

The script fetches the club's player list and profiles, calculates the
configured periods, and writes report JSON under `site/data/`. The weekly
workflow runs on Tuesdays, after AFTT has calculated weekend results. Player
profiles are fetched sequentially with a pause between requests to reduce rate limiting.
If AFTT responds with HTTP 429 or 503, the scraper retries and honors its
`Retry-After` header when provided. To inspect one player without generating
reports:

```bash
python scripts/scrape_aftt.py --debug 122065
```

Other options:

| Command | Effect |
|---|---|
| `python scripts/scrape_aftt.py --force` | Regenerate reports that have already been finalized |
| `python scripts/scrape_aftt.py --season 2026-2027` | Process only the named season |
| `python scripts/scrape_aftt.py --monthly` | Generate last month's report and archive current AFTT points/rankings |
| `python scripts/scrape_aftt.py --monthly --month 2026-09` | Generate a selected month's report |
| `python scripts/scrape_aftt.py --monthly --month 2026-09 --force-snapshot` | Explicitly replace that month's protected snapshot |

Run the unit tests with:

```bash
python -m unittest discover -s tests -v
```

To preview the website locally:

```bash
python -m http.server 8000 --directory site
```

Then open `http://localhost:8000/stats.html`.

## Publish with GitHub Pages

1. Create a public GitHub repository and upload the complete project, including
   the hidden `.github` directory.
2. In the repository, open **Settings -> Pages -> Source: GitHub Actions**.
3. Open the **Actions** tab and run **Update weekly statistics** for match
   reports or **Archive monthly rankings** for monthly point snapshots.
4. The site is available at
   `https://<username>.github.io/<repository>/`.

The `stats.yml` workflow retrieves match results every Tuesday. The separate
`monthly.yml` workflow runs on the 2nd of each month, after AFTT adds the
previous month's point changes on the 1st. Both can also be started manually
from the repository's **Actions** tab, save generated reports to `site/data/`,
and publish the site. To deploy a site change on a push to `main` without retrieving new data, include
`[deploy]` in the latest commit message. Other pushes do not deploy.

## Reports and seasons

- Period start, end, and publication dates are defined in
  `config/config.json`.
- The 2026-2027 season starts on September 1. The first-half report includes
  matches through December 20 and is generated on December 22. The second-half
  period starts January 1; the Tuesday workflow includes the January 3
  tournament after AFTT calculates its points on January 4. The full-season
  report includes matches through April 25. The first-half report file is
  `first-half.json`.
- Monthly reports cover calendar months. On the 2nd, the monthly workflow
  snapshots AFTT's current points and ranking for the previous month, alongside
  that month's match statistics. Snapshots are stored in
  `site/data/<season>/snapshots/` and are not overwritten on routine reruns.
  Correct the latest snapshot explicitly with `--force-snapshot` (or the
  matching manual workflow input). Older months can be regenerated only from
  their existing archive, never from today's AFTT totals. A monthly report
  compares points with the previous archived month and with the AFTT
  season-base points; ranking trends are shown only where an earlier ranking
  snapshot exists.
- Historical monthly rankings that were never archived are not reconstructed
  from later AFTT profiles. The first scheduled snapshot establishes the
  comparison history for subsequent months.
- Before a period's publication date, its report is marked provisional and is
  recalculated on each run.
- On and after the publication date, the report is finalized and left
  unchanged unless `--force` is used.
- Reports are stored at `site/data/<season>/<period>.json`; the script also
  refreshes `site/data/index.json` for the website's season and period menu.
- Match statistics use each match date, not the date when AFTT adds the points
  to the player's total. AFTT can display a zero-point result as `+-0 pts`;
  this remains a match and is counted in wins/losses and the win ratio.
- The ranking shown in each snapshot is the class observed on the AFTT profile.
  A change between archived snapshots is an observed trend, not an official
  promotion decision. AFTT's numerical-ranking calculator notes that point
  calculations depend on competition type and that end-of-season bonus rules
  are not simulated; consult the [official AFTT regulations](https://data.aftt.be/media/documents/reglement-classement-numerique-2026-2027.pdf)
  for formal classification decisions.

To add a season, add its period definitions to `config/config.json`. Use
`YYYY-MM-DD` dates for `from`, `to`, and `publication`, and provide a display
`label` for each period. Older reports remain available through the season
menu.

## Data validation and troubleshooting

The scraper compares match point changes with the AFTT match-day totals and
the player's current and base points. Differences are printed as warnings.
If more than 10% of player profiles cannot be retrieved or parsed, the run
stops before writing reports to avoid publishing incomplete data.

## Embed the statistics page

Copy `stats.html`, `assets/`, and `data/` into another website, or embed the page:

```html
<iframe
  src="https://<username>.github.io/<repository>/stats.html"
  style="width:100%;height:1600px;border:0"
></iframe>
```
