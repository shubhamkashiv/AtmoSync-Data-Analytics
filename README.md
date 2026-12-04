# AtmoSync data and visualization stack

This branch contains the IoT API and event processor, PostgreSQL marts, Kafka and Redis services, and a pinned Apache Superset deployment. Superset builds five reusable dashboards with ten distinct chart forms from the live marts: KPI cards, donut, time series, horizontal bar, heatmap, scatter, treemap, waterfall, Sankey, and detail tables.

## Start on Windows

Use Docker Desktop with its Linux engine and PowerShell. From this repository:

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

Superset uses the AtmoSync Analytics name, custom light and dark logos, and a matching browser icon and theme palette.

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

The dashboard builder uses the operational marts so that the five dashboards work without relying on Snowflake data refresh timing. Snowflake views are separately available as registered datasets.

The admin password is created only when the metadata database has no configured admin user. To change it later, use Superset's user management page or its `superset fab reset-password` command; editing `.env` alone does not rewrite an existing user's password.

## Data and dashboards

The service path is:

`sensor client → FastAPI → Kafka → processor → PostgreSQL marts → Superset`

Dashboard build is idempotent: it updates objects by stable names and slugs. The financial views partition values by currency. Risk is a configured threshold heuristic, not a trained prediction model; expected loss and arbitrage are estimates from supplied prices and contract details.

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

This Compose deployment is suited to a local or controlled single-host environment. Public production use still needs a TLS reverse proxy, managed secret storage, backups, and monitoring; do not expose the development services directly to the internet.
