# TT Saint-Georges Club Statistics (L193)

This project retrieves AFTT player profiles, calculates statistics for three
periods (mid-season, second half, and full season), and publishes the results
as a static website.

## Project structure

```text
.
├── config/
│   └── config.json
├── scripts/
│   └── scrape_aftt.py
├── site/
│   ├── assets/
│   │   ├── i18n.js
│   │   ├── stats.js
│   │   └── style.css
│   ├── data/
│   ├── committee.html
│   ├── index.html
│   └── stats.html
└── .github/workflows/stats.yml
```

| File | Purpose |
|---|---|
| `scripts/scrape_aftt.py` | Retrieves profiles, calculates statistics, and writes `site/data/` |
| `config/config.json` | Defines period dates and publication dates for each season |
| `site/index.html` | Club home page |
| `site/committee.html` | Committee member page |
| `site/stats.html` | Statistics page with tabs, awards, chart, and sortable table |
| `site/assets/` | Shared styles and JavaScript, including translations |
| `site/data/` | Generated JSON reports |
| `.github/workflows/stats.yml` | Generates reports and deploys the site automatically |

## Deploy once

1. Create a public GitHub repository and upload the complete project, including
   the hidden `.github` directory.
2. In the repository, open **Settings -> Pages -> Source: GitHub Actions**.
3. Open the **Actions** tab, select **Update statistics**, and click
   **Run workflow**.
4. The site is available at
   `https://<username>.github.io/<repository>/`.

## Report handling

| Report | Matches included | Finalized on |
|---|---|---|
| Mid-season | July 1, 2026 to December 12, 2026 | January 1, 2027 |
| Second half | December 13, 2026 to April 25, 2027 | May 1, 2027 |
| Full season | July 1, 2026 to April 25, 2027 | May 1, 2027 |

- Every Monday, the active period is recalculated and marked provisional.
- After the publication date, a report is finalized and becomes
  immutable. The script stores it in
  `site/data/<season>/<period>.json`.
- Calculations use each match date, not the date when AFTT adds the points to
  the player's total.
- Use `python scripts/scrape_aftt.py --force` to regenerate finalized reports.

## Add a new season

Add a new season block to `config/config.json`, for example `"2027-2028"`, with the
new period dates. Older reports remain available through the season menu.

Launch the script before July 1 to finalize the previous season. AFTT player
pages switch to the new season at that time.

## Test locally

```bash
pip install -r requirements.txt
python scripts/scrape_aftt.py --debug 122065
python scripts/scrape_aftt.py
cd site && python -m http.server 8000
```

Then open `http://localhost:8000/stats.html`.

## AFTT page changes

The script checks that match gains match the total for each match day and the
player's current points. If it detects a difference, it prints `WARNING`.
If more than 10% of player pages fail, the script writes no reports and avoids
publishing incomplete data.

## Embed the statistics page

Copy `stats.html`, `assets/`, and `data/` into another website, or embed the page:

```html
<iframe
  src="https://<username>.github.io/<repository>/stats.html"
  style="width:100%;height:1600px;border:0"
></iframe>
```
