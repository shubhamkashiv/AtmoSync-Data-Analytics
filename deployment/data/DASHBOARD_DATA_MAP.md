# AtmoSync single-dashboard data map

Superset has one dashboard with five section tabs. Its chart builder uses
mixed patterns while keeping source units and limitations clear. PostgreSQL
marts provide operational detail; Snowflake provides the five supplied
summaries and will provide Kaggle context after the new tables are loaded.

| Section | Dashboard visuals | Source and calculation | Data condition |
| --- | --- | --- | --- |
| Executive Overview | KPI cards for active containers, healthy rate, high-risk containers, open alerts, and currency-specific net opportunity; fleet risk trend and health mix | `DASHBOARD_EXECUTIVE_KPIS`, `MART_CONTAINER_HEALTH`, `MART_LIVE_MONITORING`, `MART_FINANCIAL_ARBITRAGE_LATEST` | Do not sum unlike currencies. Current marts contain one simulated container and six readings; the latest is stale. No finance opportunities are present yet. |
| Micro-Climate Monitoring | Daily temperature, humidity, and vibration bars; city comparison bar and bubble; temperature heatmap; cargo-zone comparison | `MART_CONTAINER_HEALTH`, `CITY_WEATHER_SUMMARY`, `COUNTRY_WEATHER_SUMMARY`, `SHIPMENT_ZONE_SUMMARY`, optional `KAGGLE_CITY_WEATHER_DAILY` | The sensor sample currently has one observed day, so daily bars show the available readings without suggesting a longer trend. Supplied Snowflake summaries have no time dimension. Kaggle weather is historical ambient weather, not container sensor data. The monthly anomaly heatmap appears after the Kaggle weather table is loaded. |
| Container Health & Spoilage Risk | Health-status mix, product risk score, threshold deviation table, high-risk container details | `MART_LIVE_MONITORING`, `MART_CONTAINER_HEALTH`, `MART_RISK_INTELLIGENCE` | The configured-threshold risk score is not a validated time-to-spoilage model. No shelf-life ETA is shown. |
| Arbitrage & Market Opportunities | Currency-specific quote comparison and net-opportunity waterfall when finance rows exist; matched opportunity table; historical Kaggle weekly price and regional benchmark; otherwise Snowflake shipment-completeness and source-risk context charts | `MART_FINANCIAL_ARBITRAGE_LATEST`, `MART_FINANCIAL_ARBITRAGE_BRIDGE`, `DASHBOARD_SHIPMENT_QUALITY`, `DASHBOARD_SHIPMENT_RISK`, optional `KAGGLE_AVOCADO_PRICES` | Current marts contain no financial opportunities, so source context charts are shown and labeled separately. Kaggle price is USD per avocado; shipment finance uses per-kg values. No alternate-route recommendation or distance model exists. |
| Operational Monitoring & Alerts | Persisted readings by time, latest-reading table, sensor freshness by container, open-alert counts | `MART_CONTAINER_HEALTH` and `MART_LIVE_MONITORING` | Kafka lag and historical processing status are not persisted as queryable data. Current readings are stale. |

## Shared pipeline branch compatibility

The final team branch registers its PostgreSQL connection as
`AtmoSync PostgreSQL (read-only)` and exposes `public.mart_live_monitoring`.
The visualization registration also recognizes that connection name and the
lowercase view. It creates a Superset virtual dataset for the view and derives
reading age from `last_reading_at` at query time.

That source contains one latest reading per container, with product, route,
temperature, humidity, vibration, timestamp, and `operational_status`. The
dashboard uses it for registered-container counts, telemetry coverage, latest
sensor comparisons, and latest-reading detail. Because it does not expose
history, thresholds, risk scores, active transit status, financial quotes,
route costs, event outbox, or dead-letter records, the corresponding trend,
health, arbitrage, and pipeline metrics remain unavailable under that contract.
The dashboard keeps those unavailable signals distinct from Snowflake's
aggregate shipment and weather summaries.

## Snowflake context tables

The preparation script builds these provenance-carrying tables in
`ATMOSYNC_DB.ANALYTICS`:

- `KAGGLE_CITY_WEATHER_DAILY`: city/date grain, Celsius, humidity percent,
  pressure hPa, and wind speed m/s.
- `KAGGLE_AVOCADO_PRICES`: week/region/type grain, USD per avocado, and unit
  volume.

The loader grants SELECT on the new tables to
`ATMOSYNC_SUPERSET_READONLY`. The private Superset instance has the repository's
`AtmoSync IoT Marts` connection registered with a separate read-only PostgreSQL
role. Keep stale, empty, and simulated records identifiable in chart detail and
descriptions.

## Chart performance and filters

- City history is daily grain and chart result limits stay small; raw Kaggle
  hourly files are not queried directly from the dashboard.
- Detail tables have short page limits.
- Dashboard query results are cached for 60 seconds. Automatic refresh remains
  off to avoid repeatedly querying every chart.
- Historical data is never labeled as live container telemetry.
