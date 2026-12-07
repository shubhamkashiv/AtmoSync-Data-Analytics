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

This repository includes a single-node Kafka broker for local development. It
uses Kafka's KRaft mode, so ZooKeeper is not needed. It is intended for local
testing, not production use.

### Start Kafka

From the repository root, in PowerShell:

```powershell
docker compose up -d
```

Confirm that the container is running and check its startup logs:

```powershell
docker compose ps
docker compose logs kafka
```

The broker should become available to Python clients on Windows at
`localhost:9092`. Use `kafka:19092` for clients running in another container
attached to the same Docker Compose network.

Stop Kafka but keep its data:

```powershell
docker compose down
```

The named `kafka_data` volume preserves Kafka's data when the container is
stopped or recreated. To intentionally remove that data as well, run
`docker compose down -v`.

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

Install the only additional Python dependency from the repository root:

```powershell
python -m pip install kafka-python
```

Make sure Kafka is running and the `atmosync.sensor-readings` topic exists.
Start the consumer first in one PowerShell terminal:

```powershell
python -m pipeline.kafka_consumer
```

In a second terminal, from the repository root, start the producer:

```powershell
python -m pipeline.kafka_producer
```

The producer reuses the IoT simulator settings and sends JSON readings keyed
by `container_id` to `localhost:9092`. It sends the configured number of
readings for each container at the configured interval. The consumer prints
each message key and its decoded JSON reading and environmental baseline
assessment. When Snowflake credentials are configured, valid readings are
also inserted into `ATMOSYNC_DB.RAW_DATA.SENSOR_READINGS`. Malformed JSON is
logged and skipped; invalid readings are assessed but not written. Without the
required Snowflake credentials, the consumer continues in Kafka-only mode and
logs a warning. Stop the consumer with `Ctrl+C`.

The consumer commits Kafka offsets after processing each message. A Snowflake
write failure stops consumption without committing that message, allowing it
to be retried after restart. Delivery is at-least-once: a reading may be
inserted more than once if the Snowflake insert succeeds but Kafka offset
commit fails.

### Configure Snowflake persistence

Install the project dependencies, including the official Snowflake connector:

```powershell
python -m pip install -r requirements.txt
```

Create a local `.env` file from the example, then edit it with your Snowflake
credentials. `.env` is ignored by Git and should never be committed:

```powershell
Copy-Item .env.example .env
```

Set the required values in `.env`:

```dotenv
SNOWFLAKE_ACCOUNT=<your Snowflake account identifier>
SNOWFLAKE_USER=<your Snowflake username>
SNOWFLAKE_PASSWORD=<your Snowflake password>
```

The account identifier should be the value accepted by the connector (the
account URL's hostname prefix may be used, without
`.snowflakecomputing.com`). Do not share or commit your `.env` file. Start the
consumer from the repository root:

```powershell
python -m pipeline.kafka_consumer
```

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
required. The Snowflake Python Connector opens the browser authentication flow.
For password authentication, omit `SNOWFLAKE_AUTHENTICATOR` or set it to
`snowflake`, and provide `SNOWFLAKE_PASSWORD`.

### Provision the Snowflake schema

In the Snowflake web interface, open a worksheet and select the `SYSADMIN`
role. Copy the contents of `sql/snowflake_schema.sql` into the worksheet and
run the statements. The script creates `ATMOSYNC_DB`, `RAW_DATA`, and
`SENSOR_READINGS` with `IF NOT EXISTS` checks so it is safe to rerun.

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

## Streamlit dashboard

Install the project dependencies from the repository root:

```powershell
python -m pip install -r requirements.txt
```

Run the dashboard:

```powershell
python -m streamlit run dashboard/app.py
```

## Generate and view sensor data quality

Generate a report from readings produced by the existing simulated sensor
implementation:

```powershell
python -m pipeline.generate_quality_report
```

The report is written to `data/reports/sensor_quality_report.json`. It contains
the existing validation and duplicate-reading summary fields required by the
dashboard.

Launch the dashboard:

```powershell
python -m streamlit run dashboard/app.py
```

The **Sensor Data Quality** section reads
`data/reports/sensor_quality_report.json`. If the file is absent, the dashboard
shows an empty state without generating simulated readings. No live hardware
sensor or Kafka/Snowflake connection is required for this report flow.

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

### Start Kafka

```powershell
docker compose up -d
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
4. Messages are published to the `atmosync.sensor-readings` topic.
5. The Kafka consumer reads messages and deserializes their keys and JSON
   values.
6. Malformed JSON messages are logged and skipped so the consumer can continue
   with subsequent messages.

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

The Compose service runs Kafka in KRaft mode and is available to the local
Python applications at `127.0.0.1:9092`.

### Run the consumer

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
generated, sent, and rejected totals. Stop the consumer with `Ctrl+C`.

### Run unit tests

From the repository root:

```powershell
python -m pytest -v
```
