# AtmoSync – Data Availability and Gap Analysis

**Organization:** Infotact Solutions  
**Project:** AtmoSync – Micro-Climate Arbitrage Analytics  
**Department:** Data Analytics  
**Analyst:** Shraddha Markandey  
**Date:** 3 December 2026

## 1. Objective

The objective of this analysis was to examine the available weather and shipment datasets and identify whether the required data fields for AtmoSync project features are available.

The analysis focused on dataset structure, available columns, shipment information, sensor coverage, missing values, and data availability gaps.

## 2. Dataset Overview

Two datasets were examined.

| Attribute | Weather Dataset | Shipment Dataset |
|---|---:|---:|
| Total Records | 483 | 14,398 |
| Total Columns | 15 | 107 |
| Main Data | Weather information | Shipment sensor information |

### 2.1 Weather Dataset

The weather dataset contains information about 21 cities across 8 countries.

Available fields include:
- City and Country
- Date and Timezone
- Elevation and Coordinates
- Minimum, Average and Maximum Temperature
- Precipitation
- Wind Speed
- Pressure

### 2.2 Shipment Dataset

The shipment dataset contains 14,398 records and 107 columns.

- Unique shipments: 6
- Shipment IDs: S1, S2, S3, S4, S5, S6
- Start date: 12 March 2019
- End date: 26 July 2019
- Temperature sensor zones: 9

The dataset also contains risk indicators, confidence levels, shipment status flags, sensor coverage information, and future risk-related target fields.

## 3. Data Availability for Project Features

The available dataset columns were compared with the features mentioned in the AtmoSync project README.

| Project Feature | Availability |
|---|---|
| Temperature Monitoring | Available |
| Shipment Identification | Available |
| Shipment Risk Indicators | Available |
| Confidence and Guardrail Indicators | Available |
| Future Risk Targets | Available |
| Weather Information | Available |
| Humidity Monitoring | Not Found |
| Vibration Monitoring | Not Found |
| Battery Status | Not Found |
| Network Signal | Not Found |
| Door Status | Not Found |
| Market Price Data | Not Found |
| Market Demand and Supply Data | Not Found |

The availability assessment is based on the column names and structure of the two inspected datasets.

## 4. Shipment Data Quality Analysis

The shipment dataset contains 14,398 records and 107 columns.

The missing-value analysis identified:

- Columns containing missing values: 73
- Total missing cells: 121,820
- Total dataset cells: 1,540,586
- Approximate missing-cell percentage: 7.91%

### 4.1 Sensor-wise Missing Values

| Sensor Zone | Missing Records |
|---|---:|
| Front_Top | 6,674 |
| Front_Middle | 4,182 |
| Front_Bottom | 8,007 |
| Middle_Top | 5,590 |
| Middle_Middle | 7,317 |
| Middle_Bottom | 10,145 |
| Rear_Top | 6,886 |
| Rear_Middle | 6,287 |
| Rear_Bottom | 5,788 |

Middle_Bottom contains the highest number of missing sensor readings, while Front_Middle contains the lowest among the nine zones.

## 5. Weather Data Quality Observations

The weather dataset contains 483 records and 15 columns.

The following fields have missing values across all 483 records:

| Column | Missing Records |
|---|---:|
| SNOW | 483 |
| WPGT | 483 |
| TSUN | 483 |

These fields are unavailable for analysis using the current dataset.

## 6. Identified Data Gaps

The following information was not found in the inspected datasets:

1. Humidity measurements.
2. Vibration sensor readings.
3. Battery status.
4. Network signal information.
5. Shipment door status.
6. Market prices.
7. Market demand and supply indicators.

These fields may require additional data sources or future integration before the corresponding project features can be fully supported.

## 7. Analytical Observations

- The shipment dataset provides temperature measurements across nine sensor zones.
- Shipment risk and confidence-related indicators are available.
- Future risk target columns are present for further analysis.
- Missing sensor readings should be considered during analysis and model development.
- The weather dataset supports city-wise and country-wise weather analysis.
- Some README features cannot currently be evaluated because their required data fields are unavailable.

## 8. Conclusion

The analysis identified the available data fields and limitations of the existing AtmoSync weather and shipment datasets.

The shipment dataset supports temperature monitoring, shipment risk analysis, and confidence-related analysis. The weather dataset provides additional weather information across multiple cities and countries.

However, humidity, vibration, battery, network, door status, and market-related data were not found in the inspected datasets.

This analysis provides a clear understanding of the current data availability and identifies areas requiring additional data integration for future project development.

**Status:** Data availability and gap analysis completed.