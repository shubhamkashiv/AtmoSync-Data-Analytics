# AtmoSync visualization work log

This log tracks the visualization-only delivery in dependency order. A task is
marked complete only after its stated outcome is in place.

## Task 1 — Map the existing visualization flow

**Status:** Complete

- Apache Superset 6.1.0 is already containerized, with the Snowflake SQLAlchemy
  driver pinned in the Superset image.
- `scripts/deploy.ps1` registers the five supplied Snowflake views and checks
  read access before saving the connection.
- The current dashboard builder reads PostgreSQL marts; it does not yet use the
  Snowflake datasets.
- The local `.env` exists and is Git-ignored. Its Snowflake password is still a
  placeholder, so no Snowflake connection has been registered from this
  checkout yet.
- An untracked `.vscode/` directory was present at the start and is outside this
  task's changes.

**Outcome:** The visualization flow was mapped before changing the connection
or dashboards.

## Task 2 — Connect Superset to Snowflake

**Status:** Complete

- Added a visualization-only Docker entry point so Superset can run without
  starting the Kafka, API, worker, or PostgreSQL marts.
- Extended registration to support Snowflake-only mode and keep the Snowflake
  connection read-only.
- Added a separate ignored `.env.visualization` configuration for the supplied
  Snowflake credentials and generated Superset secrets.
- Isolated the new deployment after finding existing metadata (six dashboards,
  46 charts, two connections, and one user). Its database volume remains
  untouched.
- The Snowflake account is configured using the identifier from the supplied
  account hostname.
- The original project was left stopped after its stored database password
  differed from the local `.env`; its metadata volume was preserved.

**Completion evidence:** Superset reports `access_check: passed` for all five
views and exposes them as datasets in the isolated `AtmoSync Snowflake`
connection. The original Superset metadata volume is unchanged.

## Task 3 — Build the Snowflake dashboard

**Status:** Complete

The registered schemas contain aggregate weather and shipment summaries. They
do not include timestamps, container identifiers, live telemetry, market
prices, or reroute recommendations, so this dashboard will describe the
available shipment, risk, weather, and zone summaries without presenting them
as real-time arbitrage signals.

### Profile findings

- `SHIPMENT_OVERVIEW` is a single summary row: 14,398 records across 6 unique
  shipments; 13,050 trainable, 1,195 incomplete, and 1,348 guardrail records.
- `CITY_WEATHER_SUMMARY` has 21 city rows across 8 countries, with no nulls in
  the profiled fields. `COUNTRY_WEATHER_SUMMARY` has 8 country rows.
- `SHIPMENT_RISK_SUMMARY` has four rows for risk codes 0, 1, 2, and one row
  without a risk code. The dashboard will retain that missing category as
  “Unclassified.”
- `SHIPMENT_ZONE_SUMMARY` is one wide row with nine zone averages and no unit
  column.
- None of the supplied views has a time field, so trend charts are not
  appropriate for this source set.

### Planned visual treatment

- One headline KPI and a shipment-count bar that keeps related measures in one
  query.
- A risk mix donut and compact risk detail table.
- A country temperature heatmap, city weather bubble chart, cargo-zone bar, and
  country record treemap.
- Clear source descriptions, stable natural titles, and a note that aggregates
  do not provide live shipment or arbitrage signals.

**Completion evidence:** The published dashboard is available at
`/superset/dashboard/shipment-climate-overview/` with 8 panels across 7 chart
types: KPI, horizontal bar, donut, detail table, heatmap, bubble, and treemap.
The render review confirmed the shipment KPI and Snowflake-backed quality and
risk summaries loaded. The corrected city bubble chart no longer shows the
previous metric error. All five supplied Snowflake views are represented,
along with four lightweight virtual datasets for chart-ready reshaping.

**Load reduction:** The prior layout had 12 charts. The new layout has 8
panels, uses row limits suited to the small summaries, skips unchanged virtual
dataset metadata refreshes, and runs the detailed profile only with `-Profile`.
The `-SkipRegistration` path applies chart-only edits directly to the running
Superset service, without restarting containers or reconnecting to Snowflake.

## Task 4 — Document operation and handoff

**Status:** Complete

**Completion evidence:** The README and this log describe how to start the
visualization stack, open the dashboard, and understand that refresh is manual
with a five-minute Superset data-query cache.

## Task 5 — Update Superset admin password

**Status:** Complete

The `rushi` Superset admin password was reset in the isolated metadata
database. The local ignored `.env.visualization` was updated to match; the
password value is not recorded in tracked files.

**Completion evidence:** The Superset password reset command completed
successfully.

## Task 6 — Share the dashboard over the private network

**Status:** Stopped at user request

- The LAN bind was briefly applied; the user then asked to stop and not expose
  the dashboard. The LAN binding was reverted, and the README instructions for
  LAN access were removed.
- The Compose port is restored to localhost; no shareable network endpoint is
  being provided.

**Completion evidence:** Superset health returned HTTP 200 at `127.0.0.1:8091`;
the host's Wi-Fi address refused TCP connections on port 8091. Docker reports
the service published on `127.0.0.1:8091` only.

## Task 7 — Prepare a secure public deployment package

**Status:** Complete — deployment package prepared; public host not provisioned

- Analysis confirmed the dashboard can be rebuilt on a fresh host from the five
  Snowflake views; the current local metadata volume is not part of the
  repository and should not be copied to a public server.
- The planned public topology uses a single Linux host, Caddy HTTPS, Superset
  login, private metadata/cache services, and the existing Snowflake read-only
  registration path.
- Local Superset remains loopback-bound. No public host, DNS record, or cloud
  resource has been provisioned.
- Added a public Compose overlay, Caddy HTTPS reverse proxy, private environment
  template, deployment validator/script, and a Linux VM runbook. `.env.public`
  remains ignored and absent from this checkout.
- The runbook creates a signed-in HTTPS team experience. It does not grant the
  anonymous Public role access and accurately describes the Snowflake data as
  aggregate summaries rather than live telemetry or arbitrage signals.

**Verification:** Six environment-validator tests and Python compilation pass.
The Compose merge and ports were checked with a temporary fake environment:
Superset is bound to `127.0.0.1`, Caddy publishes TCP 80/443 and UDP 443, and
the metadata database and Redis publish no host ports. Bash syntax and Caddyfile
syntax were validated in isolated tool containers. A further image-based
Superset runtime-config check could not run because Docker Desktop denied local
Docker API access during this pass. The public `up` command was not run; TLS,
DNS, and viewer sign-in require a real host and domain.

## Task 8 — Audit requested dashboard metrics and source coverage

**Status:** Complete

- The five current Snowflake views contain only pre-aggregated weather and
  shipment summaries: no container IDs, event timestamps, sensor history,
  vibration, market prices, route alternatives, or Kafka processing records.
- The repository has a separate Kafka/PostgreSQL simulator and marts with
  container health, readings, risk assessments, market prices, and net
  opportunity. The current Snowflake-only Superset instance has no connection
  to those marts, and those pipeline services are not currently running.
- The existing risk model is a configured-threshold heuristic; it is not a
  spoilage-life model. The finance mart calculates a currency-aware net
  opportunity from contract price, market price, risk score, and logistics
  cost. It does not model alternate-route distance or guarantee a reroute.

**Outcome:** The requested metrics have been mapped to their actual source
fields and gaps are documented in `deployment/data/DASHBOARD_DATA_MAP.md`.

## Task 9 — Prepare and profile public Kaggle context data

**Status:** Complete

- Prepared Kaggle's historical hourly weather dataset v2 as 67,602 daily city
  rows for 36 cities (2012-10-01 to 2017-11-30). The source temperatures were
  in Kelvin and are converted to Celsius. Humidity has 19 null city-days and
  pressure has 51; there are no duplicate city/date rows.
- Prepared Kaggle's avocado prices dataset v1 as 18,249 weekly regional rows
  (2015-01-04 to 2018-03-25), across 54 regions and conventional/organic types.
  The source price is USD per avocado, with no duplicate date/region/type keys
  and no missing or negative prices.
- Raw archives and staged CSVs remain in the ignored `data/kaggle_staging/`
  directory. Dataset source, version, license, units, and limits are documented
  in `deployment/data/KAGGLE_PROVENANCE.md`.
- Added a reproducible downloader/normalizer and a Snowflake loader that refuses
  to append to non-loader-owned rows. The loader targets only two new Kaggle
  tables and grants SELECT to the existing Superset role after loading.

**Verification:** Nine unit tests and Python compilation pass. Kaggle source
schemas, versions, and licenses were inspected before transformation.

## Task 10 — Load Kaggle tables into Snowflake

**Status:** Prepared; waiting for the separate Snowflake writer profile

- The connected `ATMOSYNC_SUPERSET_READONLY` role has USAGE on the database,
  schema, and warehouse and SELECT on the five existing views. It has no
  CREATE TABLE grant, so the two new tables cannot be created with the current
  profile.
- The user will provide a separate write-enabled profile at the ignored path
  `deployment/data/snowflake-loader.env`. Superset remains on the read-only
  role. The file is not present yet; no Snowflake write has been attempted.
- Both Kaggle sources are downloaded, profiled, normalized, and staged under
  ignored `data/kaggle_staging/`. The idempotent loader targets only the two
  new tables and grants SELECT to the existing read-only role.

## Task 11 — Build and connect the single Superset dashboard

**Status:** Complete for available sources; Kaggle charts pending Task 10

- Built one published dashboard at
  `/superset/dashboard/shipment-climate-overview/` with five section tabs and
  21 chart definitions. It uses KPIs, line trends, bars, a bubble chart, a
  temperature heatmap, a donut, and tables. The layout is driven by
  `scripts/create_atmosync_dashboard.py`.
- Registered the seven read-only PostgreSQL marts in the isolated Superset
  instance alongside the five Snowflake views. Both access checks passed.
- The local Snowflake Superset service, PostgreSQL, Kafka, Redis, API, and worker
  are running on private Docker networking; only Superset, API, and PostgreSQL
  are published on loopback. No public bind was enabled.
- The current PostgreSQL mart contains one simulated container and six readings,
  with the latest reading dated 2026-12-04 UTC; the dashboard freshness field
  classifies it as stale. No financial arbitrage rows currently exist. No demo
  events were generated during this task.
- Rebuilt Superset with a 60-second data cache. The dashboard remains manual
  refresh to avoid repeated queries.

**Verification:** The live Superset metadata contains exactly one dashboard,
five ordered tabs, and 21 charts. The builder ran successfully in the Superset
container, and the saved KPI query returns active 1, healthy 0.0%, high-risk 1,
critical 1, and open alerts 4. The latest sensor record is stale, so that
single high-risk reading should be treated as stale operational risk. Browser
review of the earlier layout found long waits and 60-second timeouts across
several panels. The dashboard was changed to section tabs to limit initial chart
loads, but a visual review of the new layout remains open because Chrome moved
to an unrelated user-selected YouTube tab during verification. The current
sensor and finance marts also have sparse/stale data.

## Task 12 — Reduce dashboard load fan-out

**Status:** Implemented and visually verified

- Reorganized the five requested sections as tabs inside the existing single
  dashboard. All 21 chart definitions remain attached to the same published
  dashboard. The active tab is the Executive Overview.
- This layout is intended to prevent hidden sections from issuing their chart
  queries during the initial page load. The persisted layout was checked for
  one tab set, five ordered section tabs, and 21 chart nodes.
- The dashboard builder completed in the running Superset container. Python
  compilation, all 9 unit tests, both PowerShell parser checks, and
  `git diff --check` passed after the layout change.
- Superset metadata confirms one published dashboard with ordered tabs and
  chart counts by tab of 6, 6, 4, 1, and 4. The saved executive KPI query
  returns active 1, healthy 0.0%, high-risk 1, critical 1, and open alerts 4.
- A browser hard refresh was needed to show the rebuilt layout after the
  builder updated Superset metadata. The Executive Overview KPIs rendered, the
  health table returned six readings, and the city summary charts rendered.

## Task 13 — Make sparse and empty sections readable

**Status:** Complete for currently available data

- Changed the fleet-risk, container temperature, humidity, vibration, and
  persisted-event daily series to time-series bars. The live sensor sample has
  six readings on one observed date, so a daily line chart had no visible
  segment. Each chart description now states the one-day sample limitation.
- Added two fallback charts to Arbitrage when there are no priced opportunity
  rows: Snowflake shipment completeness and source risk-band counts. Both are
  labeled as shipment context and explicitly not financial gain.
- Suppressed the empty matched-opportunity table until priced rows exist, so
  the Arbitrage tab no longer has a blank chart below its populated context
  charts. The section note states that no priced opportunities are available.
- Kaggle context tables remain absent in Snowflake; both sources show as
  unloaded in the latest builder run. The write-enabled Snowflake profile
  described in Task 10 has not been provided, so no write was attempted.
- The Snowflake views contain 21 city-weather, 8 country-weather, 1 shipment
  overview, 4 risk-summary, and 1 zone-summary rows. The operational marts
  contain six sensor readings and one latest-container row; the financial
  opportunity mart is empty. The first Snowflake connection took about half a
  minute to warm; the context charts rendered after it completed.
- Final Superset metadata confirms one published dashboard with five ordered
  tabs and 22 charts (6, 6, 4, 2, and 4 by tab). The five sparse daily series
  use time-series bars. Browser review confirmed the Executive KPIs, one-day
  sensor bars, health details, and populated Arbitrage context charts.
- `python -m unittest discover -s tests` passed all 9 tests; Python compilation
  and `git diff --check` passed after the final rebuild.

## Task 14 — Align Superset with the shared pipeline branch

**Status:** Implemented; shared-branch runtime check pending pipeline integration

- Added PostgreSQL registration discovery for the shared pipeline's lowercase
  `mart_live_monitoring` view and support for its existing read-only Superset
  connection name.
- Added a Superset virtual dataset that derives latest-reading age and
  visualization panels based only on fields available in that view.
- Kept active-transit, health, spoilage, financial, sensor-history, and Kafka
  processing claims out of the fallback panels because this view does not
  expose the supporting fields or records.
- Updated the dashboard data map and README with this source contract.

**Verification:** Python compilation, all 9 existing unit tests, the PowerShell
parser, and `git diff --check` passed. The local deployment completed
read-only access checks for all seven existing PostgreSQL marts and all five
Snowflake views, then rebuilt the one five-tab dashboard with 22 charts. The
current local PostgreSQL database does not contain the team's lowercase
`mart_live_monitoring` view, so its new fallback charts are ready for the team
schema but could not be exercised against that branch's running pipeline here.

## Git handoff

No commit or push will be made without the user's approval.
