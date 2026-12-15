# AtmoSync Integration Status

## Current implementation status

### Agmarknet market-price adapter
- Adapter restored at `pipeline/agmarknet_client.py`.
- Reads API configuration from environment variables.
- Normalizes Agmarknet records into the arbitrage quote contract.
- Handles missing configuration, invalid responses, request failures, and malformed records.
- Focused tests: 18 passed.
- Live API connectivity and returned market records have not been verified in this environment.
- Do not describe live Agmarknet ingestion as production-verified.

### Freight integration
- A configurable HTTP client is available at `pipeline/freight_client.py` if present in this checkout.
- A confirmed freight provider, endpoint, API documentation, credentials, and actual rate format have not been supplied.
- Provider-specific response mapping and real-rate validation remain pending.

### Weather and container mapping
- Weather/sensor validation code is present.
- A production container-to-city mapping requires approval from the data owner.
- Example mapping files and simulator metadata must not be treated as verified production mappings.

### Spoilage prediction
- Rule-based spoilage risk assessment is available.
- The supervised Random Forest workflow requires genuine spoilage labels.
- The available simulated sensor dataset does not contain verified spoilage labels.
- Do not generate artificial labels or report model accuracy using threshold-created labels.

## Validation notes
- Agmarknet adapter focused tests: 18 passed.
- Complete test suite in the current Git working copy: 229 passed.
- These results confirm code-level test coverage only; they do not verify live external API connectivity or production data.

## Remaining external dependencies
1. Confirmed Agmarknet live API connectivity and usable records.
2. Approved freight provider/API details and real transport rates.
3. Owner-approved container-to-city mapping and date coverage.
4. Genuine labelled spoilage dataset for supervised model evaluation.

## Release and verification
- Keep external inputs clearly distinguished from synthetic demo data.
- An external input is not automatically a verified input.
- Complete the full test suite and review documentation before the final pull request.
