# AtmoSync – Snowflake Analytical Views Validation

**Organization:** Infotact Solutions  
**Project:** AtmoSync – Micro-Climate Arbitrage Analytics  
**Department:** Data Analytics  
**Analyst:** Shraddha Markandey  
**Date:** 2 December 2026  
**Platform:** Snowflake SQL

## 1. Objective

The objective of this validation was to verify the five analytical views created in the Snowflake ANALYTICS schema. SQL queries were executed to check whether shipment and weather summary data could be retrieved successfully.

## 2. Validation Environment

| Component | Details |
|---|---|
| Database | ATMOSYNC_DB |
| Schema | ANALYTICS |
| Warehouse | COMPUTE_WH |
| Testing Role | ACCOUNTADMIN |
| Platform | Snowflake |

## 3. Shipment Analytical Views

### 3.1 SHIPMENT_OVERVIEW

**SQL Query:**
```sql
SELECT *
FROM ATMOSYNC_DB.ANALYTICS.SHIPMENT_OVERVIEW
LIMIT 5;
```

**Validation Result:** Query executed successfully.

Key values verified:

| Metric | Result |
|---|---:|
| Total Records | 14,398 |
| Unique Shipments | 6 |
| Incomplete Records | 1,195 |
| Fail-Safe Records | 1,195 |
| Guardrail Records | 1,348 |
| Trainable Records | 13,050 |

The view returned shipment overview information and temperature-zone averages.

### 3.2 SHIPMENT_RISK_SUMMARY

**SQL Query:**
```sql
SELECT *
FROM ATMOSYNC_DB.ANALYTICS.SHIPMENT_RISK_SUMMARY;
```

**Validation Result:** Query executed successfully.

| Risk Level | Records | Percentage |
|---|---:|---:|
| 0 | 2,419 | 16.80% |
| 1 | 104 | 0.72% |
| 2 | 10,680 | 74.18% |
| NULL | 1,195 | 8.30% |

Risk Level 2 represents the largest group in the dataset.

### 3.3 SHIPMENT_ZONE_SUMMARY

**SQL Query:**
```sql
SELECT *
FROM ATMOSYNC_DB.ANALYTICS.SHIPMENT_ZONE_SUMMARY;
```

**Validation Result:** Query executed successfully.

| Temperature Zone | Average Temperature |
|---|---:|
| FRONT_TOP | 11.76 |
| FRONT_MIDDLE | 13.86 |
| FRONT_BOTTOM | 10.95 |
| MIDDLE_TOP | 11.10 |
| MIDDLE_MIDDLE | 10.08 |
| MIDDLE_BOTTOM | 6.38 |
| REAR_TOP | 10.64 |
| REAR_MIDDLE | 10.85 |
| REAR_BOTTOM | 9.47 |

FRONT_MIDDLE recorded the highest average, while MIDDLE_BOTTOM recorded the lowest.

## 4. Weather Analytical Views

### 4.1 CITY_WEATHER_SUMMARY

**SQL Query:**
```sql
SELECT *
FROM ATMOSYNC_DB.ANALYTICS.CITY_WEATHER_SUMMARY
LIMIT 10;
```

**Validation Result:** Query executed successfully and returned 10 rows.

The output included:
- City and country
- Total records
- Average temperature
- Average minimum and maximum temperature
- Average rainfall
- Average wind speed

Sample observations:
- Tokyo: Average temperature 14.82
- Shanghai: Average temperature 16.68
- Mumbai: Average temperature 29.68
- Delhi: Average temperature 27.41

### 4.2 COUNTRY_WEATHER_SUMMARY

**SQL Query:**
```sql
SELECT *
FROM ATMOSYNC_DB.ANALYTICS.COUNTRY_WEATHER_SUMMARY;
```

**Validation Result:** Query executed successfully and returned 8 country records.

| Country | Records | Average Temperature |
|---|---:|---:|
| TH | 46 | 31.60 |
| IN | 69 | 28.86 |
| ID | 46 | 28.59 |
| VN | 46 | 28.54 |
| AE | 46 | 26.22 |
| CN | 92 | 20.43 |
| JP | 92 | 15.18 |
| KR | 46 | 13.26 |

TH recorded the highest average temperature among the listed countries, while KR recorded the lowest.

## 5. Overall Validation Summary

| Analytical View | Query Status |
|---|---|
| SHIPMENT_OVERVIEW | Successful |
| SHIPMENT_RISK_SUMMARY | Successful |
| SHIPMENT_ZONE_SUMMARY | Successful |
| CITY_WEATHER_SUMMARY | Successful |
| COUNTRY_WEATHER_SUMMARY | Successful |

All five analytical views returned data successfully during SQL testing.

## 6. Access Testing Observation

The initial attempt to use `ATMOSYNC_SUPERSET_READONLY` under the current user failed because the role was not available to that user.

The five view queries were therefore executed successfully using the `ACCOUNTADMIN` role.

Read-only role access and actual Apache Superset connectivity remain pending verification.

## 7. Conclusion

The validation confirmed that all five analytical views in the Snowflake ANALYTICS schema were accessible and returned the expected summary data during testing.

This completes the SQL validation of the shipment and weather analytical views. Further verification of read-only access and Superset connectivity will be carried out separately.

**Status:** Five Snowflake analytical views successfully validated.