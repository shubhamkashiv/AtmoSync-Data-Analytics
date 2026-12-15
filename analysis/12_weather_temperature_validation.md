# Weather Dataset – Temperature Validation

## 1. Objective
To verify whether minimum, average and maximum temperature values follow the expected logical order.

## 2. Validation Rule
TMIN ≤ TAVG ≤ TMAX

## 3. Validation Results
- Total records checked: 483
- Valid records: 481
- Invalid records: 2
- Invalid percentage: 0.41%

## 4. Identified Records

| City | Date | TMIN (°C) | TAVG (°C) | TMAX (°C) |
|---|---|---:|---:|---:|
| Osaka | 2024-04-01 | 12.6 | 10.6 | 20.7 |
| Kyoto | 2024-04-01 | 11.6 | 8.7 | 19.8 |

## 5. Source Verification
Both records were checked against the original raw CSV file. The same values were present in the original dataset and cleaned dataset.

Therefore, these anomalies were not introduced during the cleaning process.

## 6. Recommended Action
- Retain the original values.
- Flag both records as temperature consistency anomalies.
- Do not manually modify the values without a verified source.
- No Snowflake changes are required at this stage.

## 7. Conclusion
The validation identified two temperature consistency anomalies among 483 records. Both were confirmed in the original dataset. The findings have been documented without changing the source data.