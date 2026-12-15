# AtmoSync Remaining Work Runbook

This runbook records what can be completed in code and what still requires verified external inputs. Do not replace missing inputs with guessed locations, market prices, freight rates, or spoilage labels.

## 1. Weather and sensor alignment

- The existing `align_weather_sensor_observations` function performs timezone-aware local-date matching only when an explicit container-to-city mapping is supplied.
- `validate_container_city_mapping` now audits a supplied mapping against known container IDs and weather dataset cities. It reports unmapped containers and invalid city assignments without guessing.
- Start with `config/container_city_mapping.example.csv`. Populate it only from an owner-approved, verified mapping. Convert its rows to a dictionary before calling the alignment function.
- Current project dependency: verified mapping is not available. Also confirm sensor and weather date coverage; a valid mapping alone does not guarantee overlapping dates.

## 2. Market arbitrage

- `evaluate_arbitrage_opportunities` already validates quote/route fields, timestamps, duplicate fresh quotes, source attribution, and the `is_synthetic` flag.
- `synthetic_demo_market_inputs` is for demonstration only. It must never be described as actual market data.
- Real opportunity output requires verified Agmarknet market quotes and a verified freight-cost source, with currency/unit normalization and observation timestamps.
- Current project dependency: no verified Agmarknet credentials/resource configuration and no verified freight provider/data. Do not add made-up credentials or freight values. Once supplied, map provider responses into the existing quote/route contract and mark `is_synthetic=False` only for verified real inputs.

## 3. Spoilage prediction

- `assess_spoilage_risk` remains a rule-based operational indicator, not a trained spoilage prediction model.
- `train_supervised_spoilage_model` now provides a supervised Random Forest baseline workflow for a genuine labelled CSV/DataFrame. It uses only the explicitly selected sensor features, excludes IDs/timestamps by default, performs a stratified holdout split, and reports accuracy and macro-F1.
- Required columns by default: `temperature`, `humidity`, `vibration`, `spoilage_label`. Labels must come from a traceable, suitable dataset with a documented labelling method.
- The workflow deliberately rejects missing labels, a single label class, too few records, and classes too small for stratified evaluation.
- Current project dependency: no suitable verified labelled spoilage dataset is available. Therefore no trained model or accuracy claim is produced yet. Synthetic examples in tests verify code behavior only and are not model evidence.

## 4. Validation commands

Install project dependencies, then run:

```bash
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Focused tests for the updated modules:

```bash
python -m pytest -q tests/test_weather_sensor_integration.py tests/test_weather_mapping_validation.py tests/test_spoilage_predictor.py tests/test_spoilage_supervised_training.py tests/test_arbitrage.py
```

## 5. Review disclosure

Code-level validation and demo behavior are not equivalent to external integration. Until the missing verified inputs are supplied, report weather mapping, real market/freight ingestion, and supervised spoilage model training as data-dependent items.
