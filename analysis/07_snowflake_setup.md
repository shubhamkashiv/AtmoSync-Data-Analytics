# AtmoSync – Snowflake Setup and Configuration

## 1. Overview

Snowflake was used as the cloud data warehouse for the AtmoSync Data Analytics project. It supports SQL-based analysis of weather and shipment datasets.

## 2. Database Configuration

| Component | Name |
|---|---|
| Database | ATMOSYNC_DB |
| Analytics Schema | ANALYTICS |
| Warehouse | COMPUTE_WH |

## 3. Analytical Views

Five analytical views were created and successfully tested using the ACCOUNTADMIN role.

| View Name | Purpose |
|---|---|
| SHIPMENT_OVERVIEW | Overall shipment information |
| SHIPMENT_RISK_SUMMARY | Shipment risk distribution |
| SHIPMENT_ZONE_SUMMARY | Shipment sensor-zone analysis |
| CITY_WEATHER_SUMMARY | City-wise weather analysis |
| COUNTRY_WEATHER_SUMMARY | Country-wise weather analysis |

## 4. Read-Only Role Verification

The role ATMOSYNC_SUPERSET_READONLY was not available to the user during the recorded validation attempt.

Its availability and permissions therefore remain unverified.

## 5. Superset User Verification

The existence and configuration of RUSHI_SUPERSET_USER have not been independently verified in the available evidence.

The role assignment, warehouse access and permissions must be confirmed by an authorized Snowflake administrator.

## 6. Validation Results

The five analytical views returned data during testing under the ACCOUNTADMIN role.

Selected metrics were also compared between Python and Snowflake. The cross-validation report documents the results and a small rounding difference in China's average maximum temperature.

This validation does not establish read-only role access or successful Apache Superset connectivity.

## 7. Pending Verification

- Confirm the intended read-only role exists.
- Verify SELECT permissions on all five analytical views.
- Verify database, schema and warehouse access.
- Confirm the dedicated Superset user's role and configuration.
- Test the actual Apache Superset connection with the Data Visualization owner.

## 8. Conclusion

The five Snowflake analytical views were successfully tested using ACCOUNTADMIN. Selected Python-Snowflake metrics were cross-validated.

Read-only role access, dedicated Superset user configuration and dashboard connectivity remain pending verification.

**Status:** Analytical views tested; access configuration and Superset connectivity not yet verified.