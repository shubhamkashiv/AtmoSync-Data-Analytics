# AtmoSync – Shipment Data Analysis: Final Findings

**Organization:** Infotact Solutions  
**Project:** AtmoSync – Micro-Climate Arbitrage Analytics  
**Department:** Data Analytics  
**Analyst:** Shraddha Markandey  
**Platform:** Snowflake SQL  

---

## 1. Introduction

The shipment data analysis was performed as part of the AtmoSync project to examine shipment records, temperature-zone measurements, risk levels, confidence levels, and data quality indicators.

The analysis was carried out using SQL queries in Snowflake. The objective was to understand the available shipment data and prepare structured analytical views for further visualization and dashboard development.

## 2. Dataset Overview

The shipment dataset was loaded into the Snowflake database.

| Attribute | Details |
|---|---|
| Database | ATMOSYNC_DB |
| Raw Schema | RAW_DATA |
| Table Name | SHIPMENT_DATA |
| Total Records | 14,398 |
| Total Columns | 107 |
| Unique Shipment IDs | 6 |
| File Format | Parquet |

The dataset contains shipment-related information, temperature measurements from different zones, risk indicators, confidence levels, and shipment status flags.

## 3. Data Quality Analysis

Data quality checks were performed to examine record counts, duplicate records, and missing values.

### 3.1 Record and Duplicate Check

- Total records: 14,398
- Exact duplicate records: 0

The exact duplicate check did not identify any duplicate rows in the dataset.

### 3.2 Missing Temperature Values

Missing values were identified in the front temperature-zone columns.

| Column | Missing Records |
|---|---:|
| FRONT_TOP | 6,674 |
| FRONT_MIDDLE | 4,182 |
| FRONT_BOTTOM | 8,007 |

Other temperature-zone columns were also examined through SQL analysis. Missing-value counts were checked for all nine temperature zones.

## 4. Temperature Zone Analysis

Temperature measurements were analysed across nine zones:

- FRONT_TOP
- FRONT_MIDDLE
- FRONT_BOTTOM
- MIDDLE_TOP
- MIDDLE_MIDDLE
- MIDDLE_BOTTOM
- REAR_TOP
- REAR_MIDDLE
- REAR_BOTTOM

The average temperature values obtained from Snowflake were:

| Temperature Zone | Average |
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

FRONT_MIDDLE recorded the highest average value among the nine zones, while MIDDLE_BOTTOM recorded the lowest.

## 5. Risk Level Analysis

Risk levels were analysed to understand their distribution across shipment records.

| Risk Level | Total Records | Percentage |
|---|---:|---:|
| 0 | 2,419 | 16.80% |
| 1 | 104 | 0.72% |
| 2 | 10,680 | 74.18% |
| NULL | 1,195 | 8.30% |

Risk Level 2 represents the largest group in the dataset.

The analysis also identified that all 1,195 incomplete records had a NULL risk level.

## 6. Confidence Level Analysis

Confidence levels were examined along with trainable and non-trainable records.

| Confidence Level | Total Records | Trainable Records |
|---|---:|---:|
| 0 | 1,318 | 0 |
| 1 | 6,368 | 6,368 |
| 2 | 6,682 | 6,682 |
| NULL | 30 | 0 |

The analysis showed that all records under confidence levels 1 and 2 were marked as trainable, whereas confidence level 0 and NULL records were not marked as trainable.

## 7. Shipment Status Analysis

The following status indicators were examined:

| Indicator | Records |
|---|---:|
| Incomplete Records | 1,195 |
| Fail-Safe Records | 1,195 |
| Guardrail Records | 1,348 |
| Trainable Records | 13,050 |

These indicators provide information about shipment completeness, safety-related flags, guardrail status, and trainability.

## 8. Snowflake Analytics Views

Three analytical views were created in the ANALYTICS schema.

### 8.1 SHIPMENT_OVERVIEW

This view provides an overall summary of shipment records, unique shipment IDs, incomplete records, fail-safe records, guardrail records, trainable records, and selected temperature-zone averages.

### 8.2 SHIPMENT_RISK_SUMMARY

This view provides risk-level-wise record counts, percentage distribution, fail-safe counts, and guardrail counts.

### 8.3 SHIPMENT_ZONE_SUMMARY

This view provides average temperature measurements across all nine shipment temperature zones.

All three views were successfully created and verified using SELECT queries.

## 9. Tools and Technologies Used

- Snowflake
- SQL
- Parquet Dataset
- GitHub

## 10. Conclusion

The shipment dataset was successfully loaded into Snowflake and analysed using SQL.

The analysis covered dataset structure, record counts, duplicate checks, missing temperature values, temperature-zone averages, risk-level distribution, confidence-level distribution, and shipment status indicators.

Three analytical views were created and verified in the ANALYTICS schema. These views provide structured data for future dashboard development and visualization through Apache Superset.

The completed analysis establishes the foundation for the next stage of the AtmoSync project, which involves connecting Snowflake with the visualization platform and developing shipment analytics dashboards.

---

**Prepared by:**  
Shraddha Markandey  
Data Analytics – AtmoSync Project  
Infotact Solutions