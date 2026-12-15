# AtmoSync data and visualization stack

This branch contains the IoT API and event processor, PostgreSQL marts, Kafka and Redis services, and a pinned Apache Superset deployment. Both deployment paths build one AtmoSync command-center dashboard with five sections; PostgreSQL marts provide container and finance detail, while Snowflake provides the supplied summaries and optional Kaggle context tables.

## Start on Windows

Use Docker Desktop with its Linux engine and PowerShell. From this repository:
# AtmoSync-Data-Analytics
AtmoSync Micro-Climate Arbitrage Analytics Project


## Team Work Division

### 1. Shubham Kashiv – Data Engineering
- dataset/ – Original and cleaned datasets
- data_cleaning/ – Data cleaning scripts
- preprocessing/ – Data preprocessing scripts
- pipeline/ – Data pipeline development

### 2. Shraddha Markandey – Data Analysis
- notebooks/ – Jupyter notebooks
- analysis/ – Exploratory Data Analysis
- insights/ – Key findings and statistical analysis

### 3. Rushikesh – Data Visualization
- dashboard/ – Dashboard development
- visualizations/ – Charts, graphs and KPI analysis

### 4. Shared Responsibilities
- reports/ – Project reports and results
- documentation/ – Project documentation
- README.md – Project overview and setup instructions

## Local Kafka setup

This repository includes one single-node Kafka broker for local development.
It uses Kafka's KRaft mode, so ZooKeeper is not needed. The same Compose file
starts PostgreSQL, the registration API, the `sensor.raw` persistence worker,
and the outbox relay. These services are for local testing, not production use.

### Start Kafka

Create a local `.env` from `.env.example`, then set non-empty local values for
`POSTGRES_PASSWORD` and `ATMOSYNC_API_KEY`. Do not commit `.env`. From the
repository root, in PowerShell:

```powershell
docker compose up -d --build
```

Confirm that the container is running and check its startup logs:

```powershell
docker compose ps
docker compose logs kafka
```

The broker should become available to Python clients on Windows at
`localhost:9092`. Use `kafka:19092` for clients running in another container
attached to the same Docker Compose network.

The Compose `kafka-init` service provisions `sensor.raw` and
`sensor.dead_letter` on the existing broker. PostgreSQL is exposed on
`localhost:5434` by default, and the API on `http://localhost:8001`.
PostgreSQL tables and the operational `mart_live_monitoring` view are created
when a new named PostgreSQL volume is first initialized. The idempotent
`postgres-migrate` service also applies `backend/migrations/001_operational_pipeline.sql`
to existing volumes without deleting or rewriting their historical rows.
Review custom schema differences before deploying this migration to a database
that is not the project-local Compose database.

Stop Kafka but keep its data:

```powershell
docker compose down
```

The named `kafka_data` and `postgres_data` volumes preserve service data when
containers are stopped or recreated. Do not use `docker compose down -v` unless
you intentionally want to permanently delete local Kafka and PostgreSQL data.

### Register DEMO/SIMULATED containers with the backend

The registration client submits the three illustrative containers in
`iot_simulator/container_metadata.py` to the FastAPI backend. Their routes,
quantities, prices, and sensor thresholds are demo values, not real business
data. Start the backend separately, then set its URL and API key in the
PowerShell environment without placing the key in source control:

```powershell
$env:ATMOSYNC_API_BASE_URL = "http://localhost:8001"
$env:ATMOSYNC_API_KEY = "<your backend API key>"
python -m iot_simulator.container_registration
```

The client uses Bearer authentication and reports each container result. An
existing container returns HTTP 409; it is considered registered only after
the API returns and the client verifies every persisted metadata field.
`http://localhost:8001/docs` exposes the local API documentation, and
`http://localhost:8001/api/health` checks API/PostgreSQL availability.

### Configuration explained

| Setting | What it does |
| --- | --- |
| `apache/kafka:4.4.0` | Uses the official Apache Kafka JVM image with a fixed release tag. |
| `KAFKA_NODE_ID` | Gives this broker/controller its unique ID; this one-node setup uses `1`. |
| `KAFKA_PROCESS_ROLES` | Runs both the broker (which stores and serves messages) and controller (which manages cluster metadata) in this one container. |
| `KAFKA_LISTENERS` | Opens separate network endpoints for Windows clients (`HOST`), Docker clients (`INTERNAL`), and Kafka's controller (`CONTROLLER`). |
| `KAFKA_ADVERTISED_LISTENERS` | Tells clients which addresses to use after connecting: Windows uses `localhost:9092`; other Compose containers use `kafka:19092`. |
| `KAFKA_LISTENER_SECURITY_PROTOCOL_MAP` | Maps all three listener names to unencrypted `PLAINTEXT`, appropriate only for this local development setup. |
| `KAFKA_INTER_BROKER_LISTENER_NAME` | Selects the Docker-network listener Kafka uses for broker-to-broker traffic. |
| `KAFKA_CONTROLLER_LISTENER_NAMES` and `KAFKA_CONTROLLER_QUORUM_VOTERS` | Configure the controller connection and identify this node as the single KRaft controller. |
| `CLUSTER_ID` | Identifies this Kafka cluster; keep it unchanged when reusing the persisted data volume. |
| Replication and ISR settings | Set internal Kafka topic replication to `1`, because this setup has only one broker. They are not fault-tolerant settings for a multi-broker deployment. |
| `KAFKA_LOG_DIRS` and `kafka_data` | Store Kafka's message data in a named Docker volume so it survives container removal. |

## Python Kafka producer and consumer

Install the Kafka Python dependency from the repository root if it is not
already installed:

```powershell
python -m pip install kafka-python
```

Make sure the Compose services are running and register all demo containers.
The producer checks that each registration matches the stored metadata before
publishing any event. From the repository root, start the producer:

```powershell
python -m pipeline.kafka_producer
```

The producer first verifies the persisted metadata for all three demo
containers; it refuses to publish if registration is missing, mismatched, or
unavailable. It then sends enriched JSON readings keyed by `container_id` to
`localhost:9092`, including a UUID event ID, a timezone-aware UTC timestamp,
and the registered demo product and simulation source. It sends the configured
number of readings for each container at the configured interval.

The existing `pipeline.kafka_consumer` remains on the legacy
`atmosync.sensor-readings` topic and does not consume `sensor.raw`. Keep it for
legacy messages. The Docker `backend.worker` is the consumer for the canonical
`sensor.raw` topic; do not start the legacy consumer as a substitute.

## Integrated backend data flow

1. Register the illustrative metadata once with
   `python -m iot_simulator.container_registration`.
2. The simulator produces an event with `event_id`, `container_id`, `product`,
   `temperature`, `humidity`, `vibration`, an aware UTC `timestamp`, and
   `source="simulation"`. It does not invent a location.
3. The producer validates the event and publishes it to the single
   `sensor.raw` topic. Transient retries reuse the same event object and UUID.
4. The backend worker validates the event and registered container/product,
   then writes the sensor row and Snowflake outbox row in one PostgreSQL
   transaction. It commits the Kafka offset only after PostgreSQL commits.
5. Invalid, missing-metadata, and event-ID-conflict cases are persisted in
   PostgreSQL's `dead_letter_events` table and queued for `sensor.dead_letter`
   delivery. The API exposes their status and guarded replay/reconciliation
   endpoints.
6. The outbox relay retries Kafka DLQ delivery and Snowflake delivery with
   backoff. Snowflake writes use `event_id`-based `MERGE`; a failed or
   unavailable destination leaves the PostgreSQL outbox item pending.

The delivery guarantee is **at-least-once with idempotent effects**, not a
distributed atomic transaction. PostgreSQL operational records and Snowflake
historical analytical records are separate destinations. The local
`mart_live_monitoring` view describes operational simulator events; it does not
convert historical weather or shipment datasets into a live sensor feed.

The client-side registration command reads these environment variable names:
`ATMOSYNC_API_BASE_URL` and `ATMOSYNC_API_KEY`. Compose also requires
`POSTGRES_PASSWORD` and `ATMOSYNC_API_KEY`; optional service settings include
`POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PORT`, and `API_PORT`. Snowflake
settings are `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USER`, `SNOWFLAKE_PASSWORD`,
`SNOWFLAKE_AUTHENTICATOR`, `SNOWFLAKE_WAREHOUSE`, `SNOWFLAKE_DATABASE`,
`SNOWFLAKE_SCHEMA`, and `SNOWFLAKE_ROLE`. Password authentication requires the
password; external-browser authentication does not.

The Snowflake client accepts only `snowflake` and `externalbrowser` modes.
The installed connector supports additional authenticator plugins, but this
project does not configure them. A single accidental `SNOWFLAKE_USER=` prefix
inside the username value is normalized in memory; the local `.env` file is
never rewritten, and repeated prefixes are rejected. External-browser/SAML
authentication requires an interactive browser flow and may not be usable by
the unattended Compose relay.

### Configure Snowflake persistence

Install the project dependencies, including the official Snowflake connector:

```powershell
python -m pip install -r requirements.txt
```

If you do not already have a local `.env`, create one from the example, then
edit it with your local settings. Do not overwrite an existing `.env`; it is
ignored by Git and should never be committed:

```powershell
Copy-Item .env.example .env
```

Replace each `REPLACE_...` value with a unique random secret. Keep `.env` local; it is ignored by Git and excluded from Docker build contexts. For example, generate a value with:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Set a separate value for each password, the API key, and `SUPERSET_SECRET_KEY`. The initial Superset username is `rushi`; set its password only in `.env`. Start the complete stack and publish the datasets and dashboards:

```powershell
.\scripts\deploy.ps1
```

The script validates Compose, builds missing images, waits for the database, Kafka, API, Superset, and workers to report healthy, applies repeatable view migrations, grants a read-only marts role, registers datasets, and creates or updates the five dashboards. After changing Dockerfiles, run `.\scripts\deploy.ps1 -Rebuild`. It never prints connection passwords.

Superset uses the AtmoSync name, custom light and dark logos, and a matching browser icon and theme palette.

Open the services at:

- Superset: `http://localhost:8091`
- Interactive monitoring dashboard: `http://localhost:8001/dashboard`
- API health: `http://localhost:8001/api/health`
- API docs: `http://localhost:8001/api/docs`

The host ports can be changed in `.env`. Services are bound to localhost by default. PostgreSQL business data and Superset metadata use separate databases and volumes. The Superset data role can only select the prepared marts; the API and processor use a separate application role.

## Optional Snowflake views

The deployment can also register the five read-only Snowflake views:

- `CITY_WEATHER_SUMMARY`
- `COUNTRY_WEATHER_SUMMARY`
- `SHIPMENT_OVERVIEW`
- `SHIPMENT_RISK_SUMMARY`
- `SHIPMENT_ZONE_SUMMARY`

Set `SNOWFLAKE_ACCOUNT`, `SNOWFLAKE_USERNAME`, `SNOWFLAKE_PASSWORD`, `SNOWFLAKE_ROLE`, `SNOWFLAKE_WAREHOUSE`, `SNOWFLAKE_DATABASE`, and `SNOWFLAKE_SCHEMA` in `.env`. The example account uses the host prefix from the connection URL; leave `SNOWFLAKE_ACCOUNT` blank to skip Snowflake. The password is sent to the registration process over stdin and Superset stores the connection secret encrypted in its metadata database. No Snowflake secret belongs in this repository.

Registration runs a read-only `SELECT 1 ... LIMIT 1` against every listed view before saving the Snowflake connection. A successful result includes `access_check: passed` and the view names checked; any denied view fails deployment with the connection error.

The dashboard builder combines both read-only sources in one dashboard when the operational marts are registered. The Snowflake views remain separately available as datasets.

### Start only the Snowflake visualization stack

For visualization work that does not need the Kafka, API, worker, or PostgreSQL marts, set the Superset and Snowflake values in the ignored local `.env.visualization` file and run:

```powershell
Copy-Item .env.example .env.visualization
.\scripts\deploy-visualization.ps1
```

The first run creates the file and stops with a prompt to replace its `REPLACE_...` values. Fill in the Superset settings and Snowflake credentials, then run the command again.

This starts Superset, its metadata database and cache in a separate Compose project, registers the five Snowflake views as read-only datasets, and creates the one `AtmoSync | Climate & Supply Chain Command Center` dashboard. The dashboard is organized into five tabs so only the selected module needs to load. It uses KPI cards, time series, bars, a bubble chart, a donut, a heatmap, and detail tables; currency and waterfall charts appear when matched finance records are available. Query results are cached for 60 seconds. For dashboard-only changes after the first setup, use `-SkipRegistration`; it updates charts without reconnecting to Snowflake. To include an already-running PostgreSQL marts service, use `-OperationalMarts`; the script reads the ignored `.env` reader profile and connects through the loopback-published PostgreSQL port. The existing full-stack Superset metadata volume remains untouched. [Open the dashboard](http://localhost:8091/superset/dashboard/shipment-climate-overview/). The account setting accepts the account identifier from the Snowflake hostname (without `https://` or `.snowflakecomputing.com`). Registration checks access before saving the connection. Use `-Profile` to rerun the aggregate data profile or `-Rebuild` after changing the Superset image or its pinned drivers.


When the shared pipeline branch exposes only `public.mart_live_monitoring`, registration discovers that lowercase view and the dashboard adds latest-container telemetry, coverage, and reading-age panels. It does not infer in-transit status, health, spoilage risk, or profit from that view. Historical sensor trends, alert counts, Kafka processing state, market quotes, and route economics require queryable sources that the view does not expose. If no operational view is registered, the dashboard falls back to the aggregate Snowflake summaries. The two Kaggle tables appear after the separate writer profile loads them. Kaggle weather is historical ambient context and avocado price is USD per avocado; neither is container telemetry or per-kilogram shipment finance. The project has no validated time-to-spoilage model or alternate-route distance calculation, so these are identified as unavailable instead of estimated in the dashboard.

The dashboard does not auto-refresh. Superset's data-query cache is set to 60 seconds, so manual refresh can still show cached results for up to one minute, in addition to any delay in the source views.

The full `.\scripts\deploy.ps1` flow remains available when the Kafka and PostgreSQL services are also needed.

### Public team deployment

For a single Linux cloud VM with HTTPS and Superset login required, follow [the public deployment runbook](deployment/public/DEPLOY.md). It uses Caddy for automatic TLS, keeps Superset itself bound to loopback, and starts only the visualization services. It does not enable anonymous Public-role access or create any cloud resources from this repository.

The admin password is created only when the metadata database has no configured admin user. To change it later, use Superset's user management page or its `superset fab reset-password` command; editing `.env` alone does not rewrite an existing user's password.

## Data and dashboards

The service path is:

`sensor client → FastAPI → Kafka → processor → PostgreSQL marts → Superset`

Dashboard build is idempotent: it updates one dashboard by a stable slug and removes the five dashboards created by the older builder. Financial charts partition values by currency. Risk is a configured threshold heuristic, not a trained prediction model; expected loss and arbitrage are estimates from supplied prices and contract details.

The simulator is explicit and writes demo records only when run:

```powershell
docker compose exec api python simulate.py
```

## Operations

```powershell
docker compose ps
docker compose logs -f api worker superset
docker compose down
```

`docker compose down` keeps volumes. Back up both `backend-postgres-data` and `superset-db-data` before upgrades or migrations. Removing volumes deletes business records and Superset metadata, including users, datasets, charts, and dashboards.

The base Compose deployment is intended for local or controlled single-host use. The public runbook adds HTTPS and authenticated team access but remains a single-host demo deployment; for production workloads, use managed metadata storage, managed secrets, identity-provider sign-in, backups, monitoring, and a WAF. Do not expose the Superset application port or database ports directly to the internet.
Set these variable names in `.env`; keep the password and API key local and
private:

```dotenv
POSTGRES_DB=atmosync
POSTGRES_USER=atmosync_app
POSTGRES_PASSWORD=<set a private local value>
ATMOSYNC_API_KEY=<set a private local value>
SNOWFLAKE_ACCOUNT=<your Snowflake account identifier>
SNOWFLAKE_USER=<your Snowflake username>
SNOWFLAKE_PASSWORD=<your Snowflake password>
```

The account identifier should be the value accepted by the connector (the
account URL's hostname prefix may be used, without
`.snowflakecomputing.com`). Do not share or commit your `.env` file. The
canonical `sensor.raw` path uses the PostgreSQL outbox relay in Compose; recreate
that service after changing Snowflake settings:

```powershell
docker compose up -d --build outbox-relay
```

`python -m pipeline.kafka_consumer` is retained only for messages on the legacy
`atmosync.sensor-readings` topic. It requires Snowflake persistence and will not
commit malformed or failed records.

Warehouse, database, schema, and role are optional and default to the values
shown below. You can set them in the shell or add them to `.env`:

```powershell
$env:SNOWFLAKE_WAREHOUSE = "ATMOSYNC_WH"
$env:SNOWFLAKE_DATABASE = "ATMOSYNC_DB"
$env:SNOWFLAKE_SCHEMA = "RAW_DATA"
$env:SNOWFLAKE_ROLE = "SYSADMIN"
```

`SNOWFLAKE_ACCOUNT` and `SNOWFLAKE_USER` are required for persistence.
`SNOWFLAKE_PASSWORD` is required for password authentication. Warehouse,
database, schema, and role default to the values shown above.

For external-browser authentication, set:

```dotenv
SNOWFLAKE_ACCOUNT=<your account identifier>
SNOWFLAKE_USER=<your username>
SNOWFLAKE_AUTHENTICATOR=externalbrowser
```

When `SNOWFLAKE_AUTHENTICATOR=externalbrowser`, `SNOWFLAKE_PASSWORD` is not
required. The Snowflake Python Connector opens a browser authentication flow.
The Compose outbox relay is unattended; use an authentication method explicitly
approved and provisioned for that runtime. Do not change authentication mode
or credentials merely to clear a connection error.

The outbox relay keeps failed events pending and retries with capped exponential
backoff (1 to 300 seconds). It does not discard an event after repeated
failures. The authenticated `/api/v1/outbox` endpoint reports attempts, next
eligible retry time, and a sanitized error summary.

### Provision the Snowflake schema

In the Snowflake web interface, open a worksheet and select the `SYSADMIN`
role and select `ATMOSYNC_DB.RAW_DATA`. Copy the contents of
`sql/snowflake_schema.sql` into the worksheet and run the statements. For an
existing `SENSOR_READINGS` table, first verify its name and target schema, then
run `sql/migrations/001_sensor_event_idempotency.sql`; it adds `EVENT_ID`,
`PRODUCT`, and `SOURCE` with `ADD COLUMN IF NOT EXISTS`.

Do not run the migration until `python -m pipeline.check_snowflake_connection`
passes and the selected role can alter the target table. Verify the result
with `DESC TABLE ATMOSYNC_DB.RAW_DATA.SENSOR_READINGS;`. After the migration,
restart the Compose relay; pending outbox rows retry automatically. Never
manually mark pending rows delivered to bypass an unavailable destination.

Do not put account identifiers, usernames, passwords, or other credentials in
the SQL file or worksheet script. Configure the application credentials only
in the local `.env` file described above.

Verify the local Snowflake configuration and connection without inserting data:

```powershell
python -m pipeline.check_snowflake_connection
```

The command prints only configuration variable names or a PASS/FAIL health-check
result. It does not print credentials or perform sensor inserts.

## Sensor data quality checks

`pipeline.data_quality.check_data_quality()` summarizes a batch of readings
using the existing sensor validator (required fields, timestamp format,
numeric values, and sensor ranges) and flags repeated `container_id` and
`timestamp` pairs. Duplicate readings count as invalid; `validation_errors`
contains each affected reading's zero-based index and error messages.

```python
from pipeline.data_quality import check_data_quality

summary = check_data_quality([
    {
        "container_id": "CONTAINER-001",
        "timestamp": "2026-11-23T21:32:27.431",
        "temperature": 4.82,
        "humidity": 72.16,
        "vibration": 0.21,
    }
])
print(summary)
```

The summary reports total, valid, invalid, and duplicate reading counts,
along with validation errors. This utility does not connect to Kafka or
Snowflake.

Build dashboard metrics from the summary without rerunning sensor validation:

```python
from pipeline.data_quality_metrics import build_quality_metrics

metrics = build_quality_metrics(summary)
print(metrics["validity_percentage"])
```

The returned metrics include reading counts, the total number of validation
errors, and the validity percentage (rounded to two decimal places).

The default report command validates the checked-in
`datasets/processed/simulated_iot_data.csv` snapshot; it does not generate a
new sensor batch. The report records its source, simulated-data classification,
and row count in `provenance`. Regenerate the current report with:

```powershell
python -m pipeline.generate_quality_report
```

The current snapshot contains 30 valid readings, 0 invalid readings, and 0
duplicate readings. These counts describe the checked-in simulated snapshot,
not the live PostgreSQL pipeline.

Export a caller-provided summary as formatted JSON with a generation timestamp:

```python
from pipeline.data_quality_report import export_quality_report

export_quality_report(summary, "reports/data_quality.json")
```

The output directory is created if needed. If the report cannot be written,
`QualityReportExportError` is raised with a message that does not include the
file path or underlying filesystem details.

## Streamlit live analytics dashboard

The dashboard combines live data with separately labeled local analysis:

- **Live Operations & Risk** reads container registrations, each container's
  latest PostgreSQL reading, up to 500 readings per container from the last
  24 hours, and outbox counts. It assesses readings against that container's
  registered temperature, humidity, and vibration limits. History metrics
  count sampled threshold excursions; they do not infer continuous exposure
  time or spoilage probability.
- **Snowflake Analytics** reads event totals, distinct event IDs, the last
  seven days of hourly trends, and up to 500 latest rows from
  `SENSOR_READINGS` in the configured Snowflake database and schema (defaults:
  `ATMOSYNC_DB.RAW_DATA`). Event timestamps are stored as UTC
  `TIMESTAMP_NTZ`; the chart query converts its current-time cutoff to UTC.
  When readings occupy only one hour, the dashboard uses bars because a
  single-point line chart has no visible segment. An empty chart window states
  that older historical readings may still contribute to the total.
- **Data Quality Report** displays the checked-in simulated-sensor snapshot
  report, its generation time, and source provenance. The default report
  generator validates the existing CSV rather than making fresh readings.
- **Market Opportunity Demo** runs the price-spread and route-cost
  calculation against clearly fictional `DEMO-CREDITS` examples. Sample buy
  prices, sell prices, route costs, margin/return thresholds, and quote age
  are configurable. No live price or route feed is configured, so results
  are not real trading opportunities.
- **Weather & Sensor Context** charts the checked-in historical city-weather
  snapshot separately from the simulated sensor snapshot. The dashboard does
  not join them: the 483 weather rows cover 21 cities from 2024-03-25 through
  2024-04-16, while the 30 simulated sensor rows cover 2026-11-23. No verified
  container-to-city mapping exists, and the observation dates do not overlap.

Database results are cached for 30 seconds; use **Refresh live data** to
request an immediate refresh. Configure the
project's ignored `.env` file using `.env.example`; use the already-provisioned
`SNOWFLAKE_ROLE=SYSADMIN` for dashboard reads and unattended
`SNOWFLAKE_AUTHENTICATOR=snowflake` authentication. Do not use
`externalbrowser` for a headless dashboard. The dashboard executes SELECT
queries only and does not change PostgreSQL or Snowflake data.

Start the Compose dashboard at `http://localhost:8501`:

```powershell
docker compose up -d --build streamlit-dashboard
docker compose ps streamlit-dashboard
```

For local Python runs, install the dashboard dependencies and run from the
repository root so `.env` can be loaded:

```powershell
python -m pip install -r dashboard/requirements.txt
python -m streamlit run dashboard/app.py
```

Each live data source reports its own connection status; a database outage
does not hide the local context charts or report. Compose mounts the two
processed CSV files read-only for the dashboard context view.

## Market price and freight providers

`pipeline.market_data` defines `MarketPriceProvider` and
`FreightCostProvider` interfaces and routes both provider results through the
shared validation, per-unit margin calculation, freshness filtering, and
opportunity ranker in `pipeline.arbitrage`. A data.gov.in Agmarknet adapter is
available when API access is configured. It requires `DATA_GOV_IN_API_KEY`,
`AGMARKNET_RESOURCE_ID`, explicit source-to-canonical product mappings,
source and canonical price units, a conversion factor, currency, and the
source timezone. Configure the adapter in Python rather than putting secrets
in source code:

```python
from pipeline.market_data import DataGovInAgmarknetProvider

prices = DataGovInAgmarknetProvider.from_environment(
    product_mapping={"Tomato": "tomato"},
    source_price_unit="quintal",
    canonical_unit="kg",
    price_to_canonical_unit_factor=0.01,
    currency="INR",
)
```

The adapter skips unmapped commodities and rejects source-unit mismatches.
Agmarknet day-only observations are marked as day precision and interpreted
at midnight in the configured source timezone; the adapter does not invent an
intraday time. The shared ranker retains the latest fresh quote per product,
currency, unit, and market. Equal-time duplicates are resolved by a stable
source-label/price tie-break, not by input order or an assertion of source
reliability. External rows are marked `EXTERNAL INPUT — SOURCE NOT VERIFIED`:
the source feed and commodity equivalence still need operational verification.
`CsvFreightCostProvider` reads route, currency, unit, cost, attribution, and
synthetic classification from an explicitly configured CSV. Route costs must
match quote currency and normalized unit. No Agmarknet credential/resource
configuration or verified freight quotes are present in this project, so the
dashboard intentionally remains in synthetic-only demo mode.

## Weather-to-sensor alignment

`pipeline.weather_sensor.align_weather_sensor_observations()` supports a
defensible join only when the caller provides a verified
`container_id -> weather City` mapping. Sensor timestamps are interpreted as
UTC only when they contain timezone information; naive timestamps are excluded
rather than assumed to be UTC. Aware timestamps are converted to each mapped
city's weather timezone and matched by local calendar date. The result reports
missing mappings, timezone-naive/invalid timestamps, mapped/location rows,
preliminary UTC-date overlap, and matched-row count; it never infers a city
from a container ID or route. The checked-in 30-row sensor snapshot has
timezone-naive timestamps, its dates do not overlap the 483-row weather
snapshot, and no verified location mapping exists, so the dashboard shows the
weather and sensor series separately.

## Risk assessment and labelled-data model workflow

`pipeline.spoilage_predictor.assess_spoilage_risk` evaluates readings against
registered container limits when supplied, or simulator-wide baselines for
legacy callers. `NORMAL` means no monitored value is outside its configured
range, `ELEVATED` means one of temperature/humidity/vibration is outside its
range, and `HIGH` means at least two are outside. Invalid readings are marked
`UNKNOWN` and include validation reasons. These transparent rule-based levels
are operational indicators, not spoilage probabilities or validated
food-safety advice. The dashboard also summarizes recent valid/invalid sample
counts and per-sensor excursions against each registered container's limits.
It intentionally reports sampled observations, not exposure duration: sensor
sampling gaps and the product-specific effects of excursions are unknown.

No suitable labelled spoilage time-series dataset is checked in, so no model
has been trained on project data and no project accuracy is claimed. The
rule-based assessment above remains the operational baseline. An optional
training and chronological evaluation pipeline is available for future
labelled shipments:

```powershell
python -m pip install -r requirements-dev.txt
python -m pipeline.spoilage_ml path\to\labelled_sensor_readings.csv
```

The CSV contract requires these columns: `shipment_id`, timezone-aware ISO
8601 `timestamp`, numeric `temperature`, `humidity`, and `vibration`,
`spoilage_outcome` (`0` or `1`), timezone-aware `prediction_cutoff`, positive
`prediction_lead_hours`, and timezone-aware `outcome_at`. The lead hours must
match the time from the prediction cutoff to outcome time. Each shipment must
have one consistent label, cutoff, lead time, and outcome time. Feature
engineering excludes every reading after the cutoff and aggregates only
readings available at or before it (mean, minimum, maximum, standard deviation,
and count) into one shipment-level example. A class-balanced random forest is
evaluated with a chronological holdout by prediction cutoff; training labels
must have matured before the validation cutoff, and intervening shipments are
embargoed. The pipeline
reports accuracy, balanced accuracy, precision, recall, F1, ROC-AUC, average
precision, Brier score, confusion matrix, class prevalence, and majority-class
baseline scores only when both classes are present in both partitions. It
rejects insufficient or class-incomplete splits rather than silently falling
back to random validation. These metrics are meaningful only with
independently verified labels, representative shipments, a defensible
prediction horizon and outcome definition, comparison with the rule-based
baseline, and further external validation.

A defensible labelled dataset should include:

- Timestamped temperature, humidity, and vibration observations with units,
  sensor/container IDs, sampling cadence, calibration/quality flags, and
  missing-data indicators.
- A stable shipment or product-lot ID linking every sensor sequence to an
  independently verified outcome, including the outcome definition, label
  time, inspection/lab source, and censored or inconclusive outcomes.
- Product type, packaging, initial condition, storage setpoint, shipment
  start/end, route/transit context, and time outside refrigeration where
  measured. These fields are needed to distinguish product-specific effects
  from sensor correlations.
- Enough positive and negative outcomes across separate shipments and time
  periods for group-wise and temporal holdouts. Validation must split by
  shipment/lot (not random sensor rows), report class prevalence, confusion
  matrix, precision/recall, PR-AUC and calibration, and compare with a
  documented rule baseline before any deployment claim.

## Exploratory data analysis notebooks

The notebooks analyze the checked-in weather and simulated sensor snapshots
separately. They cover dataset structure, missing values and raw sentinels,
duplicates, numeric summaries, IQR review flags, distributions, correlations,
and visualizations. They do not modify source datasets or fetch external data.

- [Weather EDA](./notebooks/weather_eda.ipynb): raw, cleaned, and flagged
  weather CSVs; 2024 historical observations only.
- [Sensor EDA](./notebooks/sensor_eda.ipynb): the 30-row
  `simulated_iot_data.csv` snapshot; not live PostgreSQL/Snowflake telemetry.

From the repository root, install the development and notebook-kernel
dependencies:

```powershell
python -m pip install -r requirements-dev.txt
```

In VS Code, open either notebook, select the project `.venv` Python 3 kernel,
and choose **Run All**. The notebooks resolve dataset paths from either the
repository root or `notebooks/` working directory. Matplotlib is declared in
`requirements-dev.txt` for charts; no market, pricing, or financial data is
fabricated. See each notebook's interpretation-boundary section before using
its descriptive statistics.

## Regenerate and view sensor data quality

Regenerate the report by checking the existing simulated sensor snapshot
(without creating another simulated batch):

```powershell
python -m pipeline.generate_quality_report
```

The report is written to `data/reports/sensor_quality_report.json`. The
dashboard's **Data Quality Report** tab reads it when present; if absent, it
shows an empty state without generating simulated readings.

Use `validate_snowflake_config()` from `pipeline.snowflake_writer` to check
whether the required settings are configured without connecting to Snowflake.
It returns only a configuration status and the names of any missing variables;
it never returns credential values.

`SnowflakeWriter.health_check()` checks the connection with a read-only
`SELECT 1` query and returns `True` when Snowflake responds, or `False` when
the connection check fails. It does not modify database records.

The existing CSV generator is unchanged and can still be run separately:

```powershell
python -m iot_simulator.generate_data
```

## Project Setup

### Prerequisites

- Python
- Docker Desktop
- Git

### Clone the repository

```powershell
git clone https://github.com/shubhamkashiv/AtmoSync-Data-Analytics.git
cd AtmoSync-Data-Analytics
```

### Install dependencies

From the repository root, run:

```powershell
pip install -r requirements.txt
```

### Start the local stack

```powershell
docker compose up -d --build
```

Check the Kafka containers:

```powershell
docker compose ps
```

## Kafka Sensor Data Pipeline

The local pipeline streams simulated refrigerated-container sensor readings
through Kafka:

1. The Python IoT simulator generates readings for three containers.
2. The data validator checks required fields, ISO 8601 timestamps, and numeric
   sensor values.
3. The Kafka producer validates each generated reading and publishes valid
   readings as JSON.
4. The producer verifies registered demo metadata and adds the demo product,
   `source="simulation"`, and
   one UUID `event_id`, then publishes to `sensor.raw`.
5. The timestamp is timezone-aware UTC at measurement time; sensor values,
   generation cadence, and anomaly behavior are unchanged.
6. The Docker worker persists to PostgreSQL and its transactional outbox
   before committing Kafka offsets; the relay handles Snowflake and monitored
   dead-letter delivery.

### Prerequisites

- Python with the project dependencies installed.
- Docker Desktop with Docker Compose available.

Install the Python dependencies from the repository root:

```powershell
python -m pip install -r requirements.txt
```

### Start Kafka

From the repository root, start the Apache Kafka 4.4.0 broker:

```powershell
docker compose up -d
```

The Compose services run Kafka in KRaft mode and expose it to local Python
applications at `127.0.0.1:9092`.

### Legacy consumer (optional)

`pipeline.kafka_consumer` still reads only `atmosync.sensor-readings`. It is
not part of the `sensor.raw` to PostgreSQL to Snowflake path. Run it only when
you have legacy messages on that topic; it is not needed alongside the
canonical producer and backend worker.

In Terminal 1, from the repository root:

```powershell
python -m pipeline.kafka_consumer
```

### Run the producer

In Terminal 2, from the repository root:

```powershell
python -m pipeline.kafka_producer
```

The producer reports sent and rejected readings, then displays a summary of
generated, sent, and rejected totals. Stop the producer with `Ctrl+C`; the
Docker backend worker consumes `sensor.raw` independently.

### Run unit tests

From the repository root:

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -v
```

### Dashboards and data boundaries

The Streamlit dashboard reads operational values from PostgreSQL and
historical sensor values from Snowflake. The exported data-quality report
remains a separate simulator-based view. Historical weather datasets are not
presented as live sensor readings.

Superset is available as an optional Compose profile. It uses the official
Apache Superset 6.0.0 image with the PostgreSQL driver installed, stores its
metadata in a separate `superset_metadata` database on the existing persistent
PostgreSQL volume, and provisions a PostgreSQL source connection using a
dedicated `atmosync_superset_reader` role. The bootstrap restricts this role to
CONNECT, `public` schema USAGE, and SELECT on the existing
`public.mart_live_monitoring` view; it verifies role attributes and effective
privileges in PostgreSQL. It does not use the project application role for the
Superset data source. To prevent PostgreSQL's default PUBLIC TEMP grant from
letting the reader create temporary objects, initialization revokes TEMP from
PUBLIC on the project database; other non-superuser clients that rely on
temporary tables may need an explicit grant. Generate separate ignored
environment files for the Superset administrator and data-reader credentials,
then start the profile:

```powershell
python superset\generate_local_env.py
python superset\generate_data_reader_env.py
docker compose --env-file .env --env-file .superset.local.env --env-file .superset.data.env --profile superset up -d --build superset
docker compose --env-file .env --env-file .superset.local.env --env-file .superset.data.env --profile superset ps
```

Open `http://localhost:8088` and sign in as `atmosync-admin`; its generated
password is stored only in the ignored `.superset.local.env`. The deployed
instance has the `public.mart_live_monitoring` dataset and a published
[AtmoSync Live Container Monitoring dashboard](http://localhost:8088/superset/dashboard/atmosync-live-container-monitoring/).
Its table chart runs against the project's existing PostgreSQL view and
currently returns three container rows. On a fresh Superset metadata database,
the idempotent `superset-init` bootstrap creates the supported dataset,
table chart, and published dashboard when missing, and leaves matching
persisted objects in place. The bootstrap checks the PostgreSQL row count,
reader-role attributes, and effective CONNECT/schema/view privileges; the
read-only transaction setting is defense in depth, not the permission control.
The source connection also disables SQL Lab data-changing options. Keep both
ignored credential files local; neither replaces or modifies `.env`. Do not
remove the `superset_metadata` database or the `postgres_data` volume to stop
Superset.

The Superset dashboard must not imply real prices, route costs, or spoilage
labels: none are verified in these tables. No unsupported risk, financial, or
weather marts were added. The existing remote SQL examples reference
`ATMOSYNC_DB.RAW_DATA.WEATHER_DATA`; use them only after confirming that table
exists and represents the intended historical dataset. The checked-in weather
CSV is not loaded into Snowflake.

### Current implementation status and external data dependencies

- Market-provider interfaces, Agmarknet adapter, explicit unit normalization,
  route-cost CSV provider, net-margin ranking, and input validation are
  implemented and tested. Live prices still require an API key, resource ID,
  verified product mapping, and source review; real transport costs require
  dated carrier quotes or shipment invoices matched to route, vehicle, load,
  and refrigeration service. The dashboard remains synthetic-only.
- No labelled spoilage outcomes exist in the checked-in datasets. The
  rule-based baseline is preserved, and a shipment-level feature engineering,
  chronological validation, random-forest training, and metrics workflow is
  ready for the documented labelled CSV contract. Do not interpret that
  workflow as a trained or validated project model.
- Weather and sensor snapshots are charted separately and the explicit
  mapping/timezone join helper is tested. A real join remains blocked by the
  absent verified container-to-city mapping and non-overlapping dates. There is
  no verified Snowflake weather-table ingestion.
- Superset's optional Compose profile uses persistent metadata, read-only
  project data access, and an idempotent bootstrap for the supported dataset,
  chart, and dashboard. Only the existing operational monitoring view is
  modeled; no missing financial, risk, or weather data is invented.

### Limitations and manual verification

- Configure the environment variables above, start Compose, register demo
  containers, apply the Snowflake base schema and additive migration, and
  verify the Snowflake connection before expecting the outbox to drain.
- If Snowflake is unavailable or unconfigured, events remain in PostgreSQL's
  retryable outbox; use authenticated `/api/v1/outbox` and
  `/api/v1/dead-letters` endpoints to inspect pending deliveries and DLQ
  records. Replay or resolve dead letters only after operational review.
- Kafka is a single local broker with plaintext listeners; it is not
  production hardened or highly available.
- The project uses simulated demo readings and illustrative metadata. No
  live hardware feed or scientifically validated food-spoilage prediction is
  claimed.
