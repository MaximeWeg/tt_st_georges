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
| `.github/workflows/stats.yml` | Manually refreshes reports using settled AFTT point data |
| `.github/workflows/monthly.yml` | Refreshes monthly and eligible seasonal reports on the 2nd |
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
configured periods, and writes report JSON under `site/data/`. Seasonal reports
include matches only through the day before AFTT's latest points-update date.
Player profiles are fetched sequentially with a pause between requests to
reduce rate limiting.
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
| `python scripts/scrape_aftt.py --monthly` | Generate monthly reports through last month; capture the latest points/ranking snapshot only on the 2nd |
| `python scripts/scrape_aftt.py --monthly --month 2026-09` | Generate or reconstruct the selected month's report |
| `python scripts/scrape_aftt.py --monthly --month 2026-09 --force-snapshot` | Replace a snapshot only when run on the 2nd for the previous month |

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
3. Open the **Actions** tab and run **Update monthly AFTT statistics**. The
   separate **Refresh settled statistics manually** action is available for a
   safe, point-settled refresh between monthly runs.
4. The site is available at
   `https://<username>.github.io/<repository>/`.

The `monthly.yml` workflow runs on the 2nd of each month, after AFTT adds the
previous month's point changes on the 1st. It uses one profile collection to
refresh the previous month's report and any eligible seasonal reports. It
checks that every player's AFTT points were updated on the 1st before creating
rank/point snapshots or refreshing seasonal reports; otherwise it stops without
publishing a mixed snapshot. The workflow can also be started manually. The
weekly schedule has been removed. Manual report refreshes also stop seasonal
match totals at the latest settled-through date. To deploy a site change on a
push to `main` without retrieving new data, include
`[deploy]` in the latest commit message. Other pushes do not deploy.

## Reports and seasons

- Period start, end, and publication dates are defined in
  `config/config.json`.
- The 2026-2027 season starts on September 1. The first-half report covers
  matches through December 20 and is published on January 2, after the December
  points update. The second half starts January 1 and covers matches through
  April 25; the second-half and full-season reports are published on May 2,
  after AFTT's May 1 points update. The first-half report file is
  `first-half.json`.
- Monthly reports cover calendar months. On the 2nd, the monthly workflow
  verifies that all player profiles show the points update from the 1st, then
  archives points and the class observed on the 2nd. Snapshots are stored in
  `site/data/<season>/snapshots/` and are not overwritten on routine reruns.
  Correct the latest snapshot with `--force-snapshot` only on the 2nd and only
  for the previous month. Monthly reports show AFTT's total point change
  separately from the sum of match-event point deltas, and include per-event
  totals for comparison.
- For historical months without archived snapshots, the script can reconstruct
  point values from AFTT's dated point-history chart where a value is
  verifiable. Historical classes are not inferred from today's class and remain
  blank when no dated AFTT class snapshot exists. Ranking trends are shown only
  when both classes come from dated snapshots. Subsequent monthly snapshots
  establish a reliable comparison history.
- Before a period's publication date, its report is marked provisional and is
  recalculated on each run.
- On and after the publication date, the report is finalized and left
  unchanged unless `--force` is used.
- Reports are stored at `site/data/<season>/<period>.json`; the script also
  refreshes `site/data/index.json` for the website's season and period menu.
- Match statistics use each match date, not the date when AFTT adds the points
  to the player's total. AFTT can display a zero-point result as `+-0 pts`;
  this remains a match and is counted in wins/losses and the win ratio. Reports
  label the date through which match results are settled separately from the
  date on which the displayed class was observed.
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
