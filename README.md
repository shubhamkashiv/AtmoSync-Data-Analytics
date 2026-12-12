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

Export the summary as a formatted JSON report with a generation timestamp:

```python
from pipeline.data_quality_report import export_quality_report

export_quality_report(summary, "reports/data_quality.json")
```

The output directory is created if needed. If the report cannot be written,
`QualityReportExportError` is raised with a message that does not include the
file path or underlying filesystem details.

## Streamlit live analytics dashboard

The dashboard combines three data views:

- **Live Operations & Risk** reads container registrations, each container's
  latest PostgreSQL reading, and outbox counts. It assesses readings against
  that container's registered temperature, humidity, and vibration limits.
- **Snowflake Analytics** reads event totals, distinct event IDs, the last
  seven days of hourly trends, and up to 500 latest rows from
  `ATMOSYNC_DB.RAW_DATA.SENSOR_READINGS`.
- **Data Quality Report** displays the optional simulator-derived report.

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
does not hide the other dashboard tabs or the local report.

## Risk assessment

`pipeline.spoilage_predictor.assess_spoilage_risk` evaluates readings against
registered container limits when supplied, or simulator-wide baselines for
legacy callers. `NORMAL` means no monitored value is outside its configured
range, `ELEVATED` means one of temperature/humidity/vibration is outside its
range, and `HIGH` means at least two are outside. Invalid readings are marked
`UNKNOWN` and include validation reasons. These transparent rule-based levels
are operational indicators, not spoilage probabilities or validated
food-safety advice.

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

## Generate and view sensor data quality

Generate a report from readings produced by the existing simulated sensor
implementation:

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

Superset is **not configured or included in Compose**. It could query the
existing Snowflake sensor table, but the project's cited Superset dashboards
also require risk marts, market-price, and financial tables that are not
provisioned or verified in this branch. Those dashboards should not be
presented as complete until those sources and their definitions are available.
The existing remote SQL examples reference
`ATMOSYNC_DB.RAW_DATA.WEATHER_DATA`; use them only after confirming that table
exists and represents the intended historical dataset.

### Remaining project objectives

- The team-plan notebooks, exploratory analysis/insights, and visualization
  deliverables are not present in this repository; the weather cleaning and
  validation scripts are present.
- Micro-climate arbitrage profitability and financial exposure are not
  calculated because no verified market-price feed, business rules, or
  financial/risk marts are provisioned.
- Risk assessment currently evaluates a single latest reading against
  registered limits. It does not model exposure duration, predict spoilage,
  or estimate loss; the heuristic is not validated food-safety advice.
- Weather data cleaning is separate from the operational sensor flow; there
  is no verified Snowflake weather-table ingestion or joined live
  weather/sensor analysis in this branch.
- Superset remains deferred until the missing marts, data definitions, and
  deployment configuration are supplied.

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
