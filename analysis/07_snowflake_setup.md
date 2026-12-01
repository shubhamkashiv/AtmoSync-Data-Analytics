# AtmoSync – Snowflake Setup and Configuration

## 1. Overview

Snowflake was used as the cloud data warehouse for the AtmoSync Data Analytics project. It stores the weather and shipment datasets and provides a platform for SQL-based analysis and dashboard integration.

## 2. Database Configuration

The following database and schemas were configured:

| Component | Name |
|---|---|
| Database | ATMOSYNC_DB |
| Raw Schema | RAW_DATA |
| Analytics Schema | ANALYTICS |
| Warehouse | COMPUTE_WH |

## 3. Dataset Tables

The following datasets were loaded into Snowflake:

- WEATHER_DATA – Contains weather information for different cities.
- SHIPMENT_DATA – Contains cold-chain shipment sensor readings and related risk information.

The shipment dataset contains 14,398 records and 107 columns across 6 shipment IDs.

## 4. Analytics Views

Five analytical views were created and verified in the ANALYTICS schema.

| View Name | Purpose |
|---|---|
| CITY_WEATHER_SUMMARY | City-wise weather analysis |
| COUNTRY_WEATHER_SUMMARY | Country-wise weather summary |
| SHIPMENT_OVERVIEW | Overall shipment information |
| SHIPMENT_RISK_SUMMARY | Shipment risk distribution |
| SHIPMENT_ZONE_SUMMARY | Temperature analysis across sensor zones |

These views provide structured data for further analysis and dashboard development.

## 5. Read-Only Role Configuration

A dedicated read-only role named `ATMOSYNC_SUPERSET_READONLY` was configured for dashboard access.

The role was granted:

- USAGE permission on `ATMOSYNC_DB`.
- USAGE permission on the `ANALYTICS` schema.
- SELECT permission on the five analytical views.
- USAGE permission on the `COMPUTE_WH` warehouse.

## 6. Superset User Configuration

A dedicated Snowflake user named `RUSHI_SUPERSET_USER` was created for Apache Superset connectivity.

The user configuration included:

- Default role: `ATMOSYNC_SUPERSET_READONLY`
- Default warehouse: `COMPUTE_WH`
- Default namespace: `ATMOSYNC_DB.ANALYTICS`
- Password authentication configured.

The read-only role was granted to the Superset user to provide controlled access to analytical views.

## 7. Configuration Verification

The following SQL commands were used to verify the Snowflake configuration:

```sql
SELECT CURRENT_USER(), CURRENT_ROLE(), CURRENT_WAREHOUSE();

SHOW USERS LIKE 'RUSHI_SUPERSET_USER';

SHOW GRANTS TO USER RUSHI_SUPERSET_USER;

SHOW GRANTS TO ROLE ATMOSYNC_SUPERSET_READONLY;

SHOW VIEWS IN SCHEMA ATMOSYNC_DB.ANALYTICS;
```

The verification confirmed that the Superset user existed, the read-only role was assigned, the required permissions were granted, and all five analytical views were available.

## 8. Conclusion

Snowflake database configuration and access permissions were successfully set up for the AtmoSync project. The weather and shipment analytical views were created and verified. A dedicated read-only role and user were configured to support secure dashboard connectivity through Apache Superset.