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
└── .github/workflows/stats.yml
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
| `.github/workflows/stats.yml` | Retrieves data on schedule or manually |
| `.github/workflows/deploy.yml` | Deploys the site or is called by the statistics workflow |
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
configured periods, and writes report JSON under `site/data/`. Player profiles
are fetched sequentially with a pause between requests to reduce rate limiting.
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
3. Open the **Actions** tab, select **Update statistics**, and click
   **Run workflow**.
4. The site is available at
   `https://<username>.github.io/<repository>/`.

The `stats.yml` workflow retrieves data every Monday and can also be started
manually from the repository's **Actions** tab, saves generated reports to
`site/data/`, and passes the site to `deploy.yml` for publishing. To deploy a
site change on a push to `main` without retrieving new data, include
`[deploy]` in the latest commit message. Other pushes do not deploy.

## Reports and seasons

- Period start, end, and publication dates are defined in
  `config/config.json`.
- Before a period's publication date, its report is marked provisional and is
  recalculated on each run.
- On and after the publication date, the report is finalized and left
  unchanged unless `--force` is used.
- Reports are stored at `site/data/<season>/<period>.json`; the script also
  refreshes `site/data/index.json` for the website's season and period menu.
- Calculations use each match date, not the date when AFTT adds the points to
  the player's total.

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
