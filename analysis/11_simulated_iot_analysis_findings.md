# Simulated IoT Data Analysis – AtmoSync

## 1. Dataset Overview
- Dataset: simulated_iot_data.csv
- Total Records: 30
- Total Columns: 5
- Number of Containers: 3
- Features: Container ID, Timestamp, Temperature, Humidity and Vibration.

## 2. Data Quality Analysis
- Missing Values: 0
- Duplicate Records: 0
- All five columns contain complete records.
- No missing values or duplicate rows were detected.

## 3. Container-wise Statistical Analysis

| Container | Avg Temperature (°C) | Avg Humidity (%) | Avg Vibration |
|---|---:|---:|---:|
| CONTAINER-001 | 4.55 | 68.43 | 0.28 |
| CONTAINER-002 | 3.37 | 81.40 | 0.33 |
| CONTAINER-003 | 6.50 | 67.92 | 0.24 |

## 4. Key Findings
1. CONTAINER-003 recorded the highest average temperature of 6.50°C.
2. CONTAINER-002 recorded the highest average humidity of 81.40%.
3. CONTAINER-002 had the highest average vibration of 0.33.
4. The maximum recorded vibration was 1.10.
5. Overall average temperature was 4.81°C.

## 5. Visualizations
Three visualizations were generated:
- container_avg_temperature.png
- container_avg_humidity.png
- container_avg_vibration.png

These charts compare average environmental readings across all three containers.

## 6. Business Insights
- Container-wise monitoring can help identify differences in environmental conditions.
- CONTAINER-003 may require closer temperature monitoring.
- CONTAINER-002 may require closer humidity and vibration monitoring.
- Continuous monitoring can support early identification of unusual sensor readings.

## 7. Limitations
- The dataset contains software-generated simulated readings, not actual physical sensor measurements.
- Only 30 records and three containers are included.
- Product-specific spoilage thresholds are not available.
- Therefore, these findings do not confirm actual spoilage or predict food quality.

## 8. Conclusion
The simulated IoT dataset was successfully inspected and analyzed. Data quality checks found no missing values or duplicate records. Container-wise statistical analysis and three visualizations were completed to understand temperature, humidity and vibration patterns.
