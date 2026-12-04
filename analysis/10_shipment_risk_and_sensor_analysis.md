# Shipment Risk and Sensor Analysis

## 1. Objective
The objective of this analysis is to examine future shipment risk indicators, temperature sensor data quality, temperature patterns across different risk levels, and shipment-wise risk distribution.

## 2. Future Risk Target Analysis

The dataset contains two future risk target columns: `y_next_60_R2` and `y_next_120_R2`.

| Target | Value 0 | Value 1 | Missing |
|---|---:|---:|---:|
| y_next_60_R2 | 2,462 | 10,641 | 1,295 |
| y_next_120_R2 | 2,333 | 10,675 | 1,390 |

**Observations:**
- Both target columns contain binary values (0 and 1).
- The 120-minute target has 95 more missing records than the 60-minute target.
- These columns represent future R2 risk targets and can support future risk analysis.

## 3. Shipment-wise Sensor Missing Data Analysis

Missing readings were analyzed across nine temperature sensor positions for six shipments.

**Key Findings:**
- Shipment S1 has 100% missing readings in Front_Bottom and Middle_Bottom.
- Shipment S2 has 95.60% missing Front_Top readings and 95.64% missing Middle_Middle readings.
- Shipment S3 shows comparatively better sensor coverage, with 0% missing values in Rear_Middle.
- Shipment S4 has 63.37% missing readings in Rear_Top.
- Shipment S5 has only 0.64% missing readings in Rear_Bottom.
- Shipment S6 has 97.36% missing readings in Front_Bottom.

**Observation:** Sensor data availability varies significantly across shipments and sensor positions. Missing readings may affect the reliability of shipment condition analysis.

## 4. Temperature Statistics by Risk Level

Temperature statistics were compared across the available risk levels.

| Risk Level | Records | Average T_mean (°C) | Average T_max_window (°C) | Average T_min_window (°C) |
|---|---:|---:|---:|---:|
| 0 | 2,419 | 2.12 | 3.22 | 1.17 |
| 1 | 104 | 2.13 | 4.06 | 0.81 |
| 2 | 10,680 | 18.12 | 23.34 | 13.22 |

**Observations:**
- Risk Level 0 and Risk Level 1 have similar average temperatures.
- Risk Level 2 records show considerably higher average temperatures.
- Risk Level 2 has an average temperature standard deviation of 3.79°C.
- A total of 1,195 records have missing risk labels.

## 5. Shipment-wise Risk Distribution

| Shipment | Risk Level 0 | Risk Level 1 | Risk Level 2 | Missing |
|---|---:|---:|---:|---:|
| S1 | 552 | 17 | 1,546 | 1,031 |
| S2 | 164 | 24 | 2,284 | 144 |
| S3 | 552 | 30 | 1,575 | 5 |
| S4 | 402 | 9 | 1,746 | 5 |
| S5 | 497 | 12 | 1,525 | 5 |
| S6 | 252 | 12 | 2,004 | 5 |

**Key Findings:**
- S2 has the highest number of Risk Level 2 records (2,284).
- S6 has the second-highest number of Risk Level 2 records (2,004).
- S1 has the highest number of missing risk labels (1,031).

## 6. Shipment-wise Average Temperature

| Shipment | Average Temperature (°C) | Maximum Window Temperature (°C) | Minimum Window Temperature (°C) |
|---|---:|---:|---:|
| S1 | 14.63 | 16.76 | 12.30 |
| S2 | 19.07 | 23.52 | 15.39 |
| S3 | 12.85 | 18.25 | 7.96 |
| S4 | 15.78 | 21.58 | 12.28 |
| S5 | 10.82 | 13.28 | 9.20 |
| S6 | 16.31 | 22.45 | 7.81 |

**Observations:**
- S2 has the highest average temperature (19.07°C).
- S5 has the lowest average temperature (10.82°C).
- S2 also has the highest number of Risk Level 2 records.

## 7. Conclusion

The analysis identifies differences in temperature patterns, risk distribution, and sensor data availability across six shipments. Shipment S2 contains the highest number of Risk Level 2 records, while S1 has the largest number of missing risk labels. Sensor coverage also varies significantly by shipment and position.

These findings can support further shipment monitoring and risk analysis. Missing sensor readings and risk labels should be considered when interpreting results.