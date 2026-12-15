# Kaggle context datasets

These sources add historical market and city-weather context. They are not
container telemetry and do not contain AtmoSync shipment identifiers.

| Snowflake table | Source/version | Grain and coverage | License and attribution |
| --- | --- | --- | --- |
| `KAGGLE_CITY_WEATHER_DAILY` | [Historical Hourly Weather Data 2012–2017](https://www.kaggle.com/datasets/selfishgene/historical-hourly-weather-data), v2 | Daily city aggregates derived from hourly weather across 36 US, Canadian, and Israeli cities; source observations span 2012–2017. | Open Database License; contents identified as database contents. Attribute the Kaggle dataset and its underlying provider in derivative database documentation. |
| `KAGGLE_AVOCADO_PRICES` | [Avocado Prices](https://www.kaggle.com/datasets/neuromusic/avocado-prices), v1 | Weekly US regional average retail price per avocado, type, and volume; 2015–2018. | Open Database License; contents © original authors. Attribute the dataset and preserve the license notices for any derivative database. |

The avocado price is **USD per avocado**, not wholesale price per kilogram.
Regional price spreads are historical reference spreads and omit freight,
handling, contract prices, spoilage loss, and route feasibility. They must not
be described as net shipment arbitrage or expected profit. The weather source
is historical ambient city weather; it is not measured inside a cargo container.

Kaggle notes that dataset licenses and use conditions vary by source; verify the
source card and comply with its terms before external redistribution. See
[Kaggle's license guidance](https://www.kaggle.com/page/license-disclaimer).
