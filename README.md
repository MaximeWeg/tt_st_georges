# TT Saint-Georges Club Portal (L193)

This project retrieves AFTT player profiles, calculates season statistics, and
serves a public club website plus a private statistics portal. Supabase
PostgreSQL stores the reports and is hosted independently of the club
administrator's PC. Supabase Auth and PostgreSQL Row Level Security (RLS)
control access to private data.

The public website must not contain player reports or contact details. Club
members sign in with individual accounts to view sporting results; only
committee accounts can view player contact details.

## Project structure

```text
.
├── .github/workflows/
│   ├── deploy.yml
│   └── stats.yml
├── scripts/
│   ├── scrape_aftt.py
│   ├── import_supabase.py
│   ├── restore_supabase.py
│   └── aftt_stats/
├── site/
│   ├── assets/
│   │   ├── stats.js
│   │   ├── supabase-config.js
│   │   └── ...
│   ├── committee.html
│   ├── index.html
│   └── stats.html
├── supabase/migrations/
├── tests/
├── config/config.json
└── requirements.txt
```

| Component | Purpose |
|---|---|
| `scripts/aftt_stats/` | Fetches AFTT profiles and generates season reports |
| `scripts/restore_supabase.py` | Restores finalized private reports to a temporary cache before scraping |
| `scripts/import_supabase.py` | Sends generated reports to the database through a restricted RPC |
| `supabase/migrations/` | Defines the PostgreSQL schema, roles, and RLS policies |
| `site/stats.html` and `site/assets/stats.js` | Authenticated statistics portal |
| `site/assets/supabase-config.js` | Public Supabase project URL and publishable key |
| `.github/workflows/stats.yml` | Weekly/manual scrape, database sync, and website deploy |
| `tests/` | Unit tests for report parsing, statistics, and database sync |

## Create and configure Supabase

Create a Supabase project for the club and select an EU region (for example,
Central EU/Frankfurt, or the nearest available EU region). The database and
authentication run in Supabase, so records stay available while your PC is
off. A managed project may have a recurring cost, plan limits, and provider
backup policies; confirm these before production use.

1. In the Supabase project, open **SQL Editor** and run the migration in
   `supabase/migrations/20261204000000_club_portal.sql`. In **Data API
   Settings**, disable automatically exposing new tables if that setting is
   available; every future table must have explicit grants and RLS policies.
2. In **Authentication -> Settings**, disable public sign-ups, require email
   verification, set a password minimum of at least 12 characters, retain
   Supabase's rate limits/abuse protections, and allow
   the deployed `stats.html` URL as an authentication redirect. Invite members
   individually; do not share one club-wide password. The portal guides
   committee/admin users through TOTP MFA enrollment and verification; the
   database requires AAL2 before it returns contact details.
3. In **Project Settings -> API**, copy the project URL and publishable (or
   legacy `anon`) key into `site/assets/supabase-config.js`. These values are
   visible in the browser by design. RLS is the security boundary. Never put a
   service-role key, secret key, or database password in this file.
4. Invite a user under **Authentication -> Users**. Use that user's UUID to
   grant the role from the SQL Editor:

   ```sql
   insert into public.club_roles (user_id, role)
   values ('AUTH_USER_UUID', 'member')
   on conflict (user_id) do update set role = excluded.role;
   ```

   Use `committee` for committee members and `admin` for trusted administrators.
   Only a Supabase project administrator should grant roles. The portal does
   not offer public registration or let users change their role.
5. In GitHub repository **Settings -> Secrets and variables -> Actions**, add:
   - Repository variable `SUPABASE_URL` with the project URL.
   - Repository secret `SUPABASE_SERVICE_ROLE_KEY` with the legacy
     `service_role` key from Supabase API settings. This credential bypasses
     RLS; keep it only in GitHub Actions and rotate it if exposed.
6. Test with separate member and committee accounts. Confirm a member can see
   season reports but cannot read `player_contacts`, and a committee account
   can see contacts. RLS must enforce this even if someone bypasses the website
   and calls the API directly.

The application stores AFTT license, name, ranking, and the per-season sporting
statistics from the existing report format. Contact email/phone are maintained
separately in `player_contacts` and are visible only to committee/admin roles.
No membership or payment status is collected. Do not store passwords,
payment-card/bank details, or unnecessary personal information.

## Run locally

Use Python 3.8 or newer. From the repository root, create an environment and
install the dependencies:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Generate reports:

```bash
python scripts/scrape_aftt.py
```

By default, generated reports and the cache are written under the ignored
`.cache/aftt-reports/` directory, never under the public website. Set
`AFTT_OUTPUT_DIRECTORY` to change this path. To import locally, provide
`SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` through a local secret manager
or process environment, then run `python scripts/restore_supabase.py`,
`python scripts/scrape_aftt.py`, and `python scripts/import_supabase.py` in
that order. Never save the service-role key in the repository or shell scripts.

Other scraper options:

| Command | Effect |
|---|---|
| `python scripts/scrape_aftt.py --force` | Regenerate finalized reports |
| `python scripts/scrape_aftt.py --season 2026-2027` | Process only the named season |
| `python scripts/scrape_aftt.py --debug 122065` | Inspect one AFTT player page |

Run the unit tests:

```bash
python -m unittest discover -s tests -v
```

To preview the public website locally, run:

```bash
python -m http.server 8000 --directory site
```

Then open `http://localhost:8000/stats.html`. The portal requires the
Supabase project URL/key, an invited account, the migration, and a role grant.

## Publish and update statistics

Enable **Settings -> Pages -> Source: GitHub Actions**. The `Update statistics`
workflow runs every Monday or manually from the Actions tab. It:

1. Restores finalized reports from Supabase into a temporary runner directory.
2. Scrapes AFTT and generates reports in that temporary directory.
3. Imports reports into Supabase using the GitHub Actions service-role secret.
4. Deploys the static website shell; report JSON is not committed or included
   in the Pages artifact.

Configure Supabase and the GitHub Actions variable/secret before running the
workflow. Other site changes can be deployed from the `main` branch by including
`[deploy]` in the latest commit message. Deploy this source with `[deploy]`
promptly to replace the previous public statistics page and report paths; until
that deployment completes, the old published website may still be accessible.
The new portal will show a setup message until its Supabase project URL and
publishable key are configured. Run the statistics workflow only after its
GitHub Actions URL variable and service-role secret have also been configured.

## Test on a branch before `main`

The statistics workflow is branch-safe: pushes and pull requests on other
branches run only the Python tests and syntax checks. They do not use Supabase
secrets or publish GitHub Pages. The production scrape/import/deploy jobs run
only from `main`. The deploy workflow also refuses to publish from another
branch. If you manually start the statistics workflow, select the feature
branch under **Use workflow from**; running it from `main` imports production
data and deploys the site.

From the current checkout, create a test branch; uncommitted changes will stay
in your working tree on the new branch:

```bash
git switch -c test/supabase-portal
git status --short
```

Run tests locally with `python -m unittest discover -s tests -v`. For a live
portal test, use a separate Supabase staging project with dummy accounts/data,
apply the migration there, and put that project's URL and publishable key in
`site/assets/supabase-config.js` only for the test. Add
`http://localhost:8000/stats.html` to that staging project's allowed redirect
URLs, then preview with `python -m http.server 8000 --directory site`. Before
merging, restore the production URL/key (or the unconfigured placeholders if
production is not set up yet). Never use a production service-role key in the
browser or a staging workflow.

When ready, push only the test branch:

```bash
git add .
git commit -m "Add private club statistics portal"
git push -u origin test/supabase-portal
```

GitHub Actions will run the branch tests. Open a pull request when you are
ready for review. GitHub Pages is production-only here; local preview (or a
separate staging host) is needed to test the visual portal without replacing
the live site.

## Seasons and data handling

- Season periods and dates are configured in `config/config.json`.
- Provisional reports are recalculated on each run. Finalized reports remain
  unchanged unless `--force` is used.
- Reports are stored in Supabase tables: `season_reports`,
  `player_statistics`, and `players`.
- The scraper uses match dates, not the date when AFTT adds points to a total.
- To add a season, add its period definitions to `config/config.json` using
  `YYYY-MM-DD` dates and a display label.
- Add or update contact email/phone in Supabase's Table Editor as a committee
  administrator. RLS permits committee-only contact access.

The scraper compares match point changes with AFTT match-day totals and player
current/base points. If more than 10% of player profiles cannot be retrieved or
parsed, the run stops before writing reports.

## Security, backups, and privacy

- The statistics page's previous hard-coded password was not real protection:
  the value was in browser JavaScript and report URLs were public. The page now
  uses Supabase Auth and database RLS; there is no shared password.
- The browser contains only the Supabase URL and publishable/anon key. RLS
  allows only club roles to read statistics and only committee/admin roles to
  read or change contacts.
- Public Pages deployment excludes generated reports. At the time this setup
  was added, the repository history contained only an empty report index, not
  player report payloads. Previously downloaded or shared copies cannot be
  made private by this change. A new deployment removes old files from the
  current Pages version, but cannot recall copies or caches outside it.
- Supabase is a third-party processor of personal data. The club should decide
  who administers access, remove accounts when appropriate, minimize retained
  contact details, and confirm its GDPR/privacy obligations before production,
  including guardian/privacy requirements if any players are minors.
- Configure backups according to the selected Supabase plan and periodically
  test restoring one. A database that is available while your PC is off still
  needs an administrator, working billing/plan, and recovery procedures.

## Troubleshooting

- A login without a `club_roles` row has no portal access; invite the user and
  grant a role using the SQL Editor.
- A committee member with no contacts sees an empty contact list; add contacts
  to `player_contacts` in Supabase Table Editor.
- A failed statistics workflow usually indicates missing Actions configuration,
  a database migration not yet applied, or an invalid service-role key. Check
  the Actions log; do not print secrets while debugging.
- The scraper refuses to publish partial reports when too many player profiles
  fail. Resolve AFTT availability/layout issues and rerun the workflow.
