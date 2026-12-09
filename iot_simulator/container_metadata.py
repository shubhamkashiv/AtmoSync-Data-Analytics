"""Illustrative-only container registration metadata for local demos.

These DEMO/SIMULATED values are not real business, route, pricing, or
product-specific safety data.
"""

DEMO_METADATA_LABEL = "DEMO/SIMULATED"

CONTAINER_REGISTRATION_REQUIRED_FIELDS = (
    "container_id",
    "product",
    "quantity_kg",
    "origin",
    "destination",
    "currency",
    "min_temp_c",
    "max_temp_c",
    "max_humidity_pct",
    "max_vibration_g",
    "contract_price_per_kg",
    "logistics_cost",
)

DEMO_CONTAINER_METADATA = {
    "CONTAINER-001": {
        "container_id": "CONTAINER-001",
        "product": "DEMO-PRODUCT-001",
        "quantity_kg": 1000.0,
        "origin": "DEMO-ORIGIN-001",
        "destination": "DEMO-DESTINATION-001",
        "currency": "USD",
        "min_temp_c": 2.0,
        "max_temp_c": 8.0,
        "max_humidity_pct": 85.0,
        "max_vibration_g": 0.5,
        "contract_price_per_kg": 2.5,
        "logistics_cost": 125.0,
    },
    "CONTAINER-002": {
        "container_id": "CONTAINER-002",
        "product": "DEMO-PRODUCT-002",
        "quantity_kg": 750.0,
        "origin": "DEMO-ORIGIN-002",
        "destination": "DEMO-DESTINATION-002",
        "currency": "USD",
        "min_temp_c": 2.0,
        "max_temp_c": 8.0,
        "max_humidity_pct": 85.0,
        "max_vibration_g": 0.5,
        "contract_price_per_kg": 3.75,
        "logistics_cost": 95.0,
    },
    "CONTAINER-003": {
        "container_id": "CONTAINER-003",
        "product": "DEMO-PRODUCT-003",
        "quantity_kg": 1200.0,
        "origin": "DEMO-ORIGIN-003",
        "destination": "DEMO-DESTINATION-003",
        "currency": "USD",
        "min_temp_c": 2.0,
        "max_temp_c": 8.0,
        "max_humidity_pct": 85.0,
        "max_vibration_g": 0.5,
        "contract_price_per_kg": 4.25,
        "logistics_cost": 150.0,
    },
}
