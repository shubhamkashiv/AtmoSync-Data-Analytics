# AtmoSync – Weather Data Analysis: Final Findings

**Project:** AtmoSync – Micro-Climate Arbitrage Analytics  
**Organization:** Infotact Solutions  
**Role:** Data Analytics  
**Analyst:** Shraddha Markandey  
**Platform:** Snowflake SQL

## 1. Objective

The objective of this analysis was to explore weather data across different cities and countries, identify temperature and rainfall patterns, analyze wind speed, and perform data-quality checks using SQL queries in Snowflake.

## 2. Dataset Overview

- Total records: 483
- Total cities: 21
- Total countries: 8
- Date range: 25 March 2024 to 16 April 2024
- Total columns: 15

The dataset contains city, country, date, temperature, rainfall, wind speed, elevation, coordinates and other weather-related fields.

## 3. Overall Weather Statistics

The overall analysis showed:

- Average temperature: approximately 23.12°C
- Average precipitation: approximately 3.76

## 4. City-wise Weather Analysis

City-wise analysis was performed using average temperature, minimum temperature, maximum temperature and rainfall.

**Key findings:**
- Bangkok recorded the highest average temperature of 31.86°C.
- Busan recorded the lowest average temperature of 12.98°C.
- The analysis helped compare weather conditions across 21 cities.

A `CITY_WEATHER_SUMMARY` analytical view was created in Snowflake.

## 5. Country-wise Weather Analysis

Country-wise analysis was performed using total records, average temperature, minimum temperature, maximum temperature, rainfall and wind speed.

A `COUNTRY_WEATHER_SUMMARY` analytical view was successfully created in Snowflake.

## 6. Monthly Weather Analysis

The monthly analysis produced the following results:

| Month | Average Temperature | Average Rainfall |
|---|---:|---:|
| March 2024 | 21.94°C | 4.28 |
| April 2024 | 23.63°C | 3.54 |

**Observation:**
- April recorded a higher average temperature than March.
- March recorded higher average rainfall than April.

## 7. Additional Analysis Performed

The following analyses were also performed using SQL:

- Highest and lowest recorded temperatures
- City-wise temperature variation
- Average, maximum and minimum wind speed
- Average, maximum and total rainfall
- Rainy days and rainy-day percentage
- Missing-value analysis
- Duplicate-record verification

## 8. Data Quality Findings

The dataset contains 483 records and 15 columns.

The missing-value checks identified:

| Column | Missing Records |
|---|---:|
| ELEVATION | 0 |
| TIMEZONE | 0 |
| COORDINATES | 0 |
| PRES | 0 |
| SNOW | 483 |
| WPGT | 483 |
| TSUN | 483 |

The other eight initially checked columns (CITY, COUNTRY, DATE, TAVG, TMIN, TMAX, PRCP and WSPD) also had zero missing values.

The duplicate-record query returned zero rows, indicating no duplicate CITY, COUNTRY and DATE combinations were found.

**Data quality observation:** SNOW, WPGT and TSUN have no available values in the 483 records. These fields should be treated as unavailable and not used for further analysis unless valid data becomes available.

## 9. Snowflake Implementation

The following work was completed in Snowflake:

- Weather dataset stored in `ATMOSYNC_DB.RAW_DATA.WEATHER_DATA`.
- SQL-based weather analysis performed.
- Data-quality checks executed.
- `CITY_WEATHER_SUMMARY` view created successfully.
- `COUNTRY_WEATHER_SUMMARY` view created successfully.
- Analytical results verified through query outputs.

## 10. Conclusion

The weather dataset was successfully explored and analyzed using Snowflake SQL. City-wise, country-wise and monthly weather patterns were examined. Data-quality checks were also performed to identify missing values and duplicate records.

The created analytical views provide structured weather summaries that can be used in the next stages of the AtmoSync project, including dashboard development and further data integration.

**Status:** Weather SQL analysis and initial analytical views completed.