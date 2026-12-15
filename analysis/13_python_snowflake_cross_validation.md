# Python and Snowflake Cross-Validation Report

## 1. Objective

The objective of this validation was to compare analytical results generated using Python and Pandas with the corresponding Snowflake analytical views in the AtmoSync project.

The validation focused on record counts, shipment summaries, sensor averages, risk classifications, and weather aggregations.

## 2. Shipment Data Validation

Dataset: `dataset/w60_all.parquet`

- Total records: 14,398
- Unique shipments: 6
- Shipment IDs: S1, S2, S3, S4, S5, S6

Python and Snowflake reported matching total record counts and unique shipment counts.

### Classification Flag Validation

| Classification Flag | Python Count | Snowflake Count |
|---|---:|---:|
| Incomplete Records | 1,195 | 1,195 |
| Fail-safe Records | 1,195 | 1,195 |
| Guardrail Records | 1,348 | 1,348 |
| Trainable Records | 13,050 | 13,050 |

### Flag Combination Analysis

| Incomplete | Fail-safe | Guardrail | Trainable | Records |
|---|---|---|---|---:|
| False | False | False | True | 13,050 |
| False | False | True | False | 153 |
| True | True | True | False | 1,195 |

The analysis confirms that classification flags can overlap. All 1,195 incomplete records are also marked as fail-safe and guardrail records.

## 3. Shipment Risk Summary Validation

Python and Snowflake produced matching risk-level-wise counts.

| Risk Level | Total Records | Percentage |
|---|---:|---:|
| 0 | 2,419 | 16.80% |
| 1 | 104 | 0.72% |
| 2 | 10,680 | 74.18% |
| Missing | 1,195 | 8.30% |
| Total | 14,398 | 100% |

Additional flag counts also matched:

- Risk Level 0: 0 fail-safe, 0 guardrail
- Risk Level 1: 0 fail-safe, 0 guardrail
- Risk Level 2: 0 fail-safe, 153 guardrail
- Missing risk level: 1,195 fail-safe, 1,195 guardrail

## 4. Shipment Sensor Zone Validation

The nine sensor-position averages were compared between Python and Snowflake.

| Sensor Position | Python | Snowflake |
|---|---:|---:|
| Front_Top | 11.76 | 11.76 |
| Front_Middle | 13.86 | 13.86 |
| Front_Bottom | 10.95 | 10.95 |
| Middle_Top | 11.10 | 11.10 |
| Middle_Middle | 10.08 | 10.08 |
| Middle_Bottom | 6.38 | 6.38 |
| Rear_Top | 10.64 | 10.64 |
| Rear_Middle | 10.85 | 10.85 |
| Rear_Bottom | 9.47 | 9.47 |

All nine sensor averages matched.

## 5. Weather Dataset Validation

Dataset: `dataset/weather_data_cleaned.csv`

- Total records: 483
- Unique cities: 21
- Unique countries: 8
- Records per city: 23

### 5.1 City-wise Summary

The following metrics were compared for all 21 cities:

- Total records
- Average temperature
- Average minimum temperature
- Average maximum temperature
- Average rainfall
- Average wind speed

All six metrics matched between Python and the Snowflake CITY_WEATHER_SUMMARY view for all 21 cities.

### 5.2 Country-wise Summary

Country-wise aggregation was validated for all eight countries.

| Country | Total Records | Average Temperature |
|---|---:|---:|
| AE | 46 | 26.22 |
| CN | 92 | 20.43 |
| ID | 46 | 28.59 |
| IN | 69 | 28.86 |
| JP | 92 | 15.18 |
| KR | 46 | 13.26 |
| TH | 46 | 31.60 |
| VN | 46 | 28.54 |

All country record counts and weather metrics matched, except for a small rounding difference in China's average maximum temperature.

### 5.3 Rounding Difference Investigation

For China (CN), the average maximum temperature was displayed as:

- Python: 25.02
- Snowflake: 25.03
- Exact Snowflake average: 25.0250000
- Snowflake rounded to four decimal places: 25.0250

The difference is due to the rounding conventions used by Pandas and Snowflake at the halfway value. It is not evidence of a difference in the underlying average.

## 6. Validation Summary

| Validation Area | Result |
|---|---|
| Shipment record count | Matched |
| Unique shipment count | Matched |
| Classification flag counts | Matched |
| Risk-level-wise counts | Matched |
| Risk-level-wise flag counts | Matched |
| Nine sensor averages | Matched |
| City-wise weather summary | Matched |
| Country-wise weather summary | Matched, rounding difference explained |

## 7. Conclusion

The selected analytical metrics calculated in Python were compared with their corresponding Snowflake views.

The shipment record counts, classification counts, risk-level summaries, all nine sensor averages, city-wise weather aggregations, and country-wise weather aggregations showed agreement.

The small difference observed in China's average maximum temperature was explained by rounding conventions.

This validation provides evidence of consistency between the selected Python analytical results and Snowflake analytical views.

Note: This exercise validates the selected metrics and aggregations only. It does not establish complete end-to-end pipeline validation, data freshness, or record-by-record equivalence across every field.
