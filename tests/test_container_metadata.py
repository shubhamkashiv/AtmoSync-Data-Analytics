"""Tests for illustrative container registration metadata."""

import re

from iot_simulator.config import CONTAINER_IDS
from iot_simulator.container_metadata import (
    CONTAINER_REGISTRATION_REQUIRED_FIELDS,
    DEMO_CONTAINER_METADATA,
    DEMO_METADATA_LABEL,
)


EXPECTED_REGISTRATION_FIELDS = {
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
}


def test_metadata_is_explicitly_demo_and_covers_simulator_containers():
    assert DEMO_METADATA_LABEL == "DEMO/SIMULATED"
    assert set(DEMO_CONTAINER_METADATA) == set(CONTAINER_IDS)


def test_each_container_has_all_backend_registration_fields():
    assert set(CONTAINER_REGISTRATION_REQUIRED_FIELDS) == EXPECTED_REGISTRATION_FIELDS

    for container_id, metadata in DEMO_CONTAINER_METADATA.items():
        assert set(metadata) == EXPECTED_REGISTRATION_FIELDS
        assert metadata["container_id"] == container_id
        assert metadata["product"].startswith("DEMO-")
        assert metadata["origin"].startswith("DEMO-")
        assert metadata["destination"].startswith("DEMO-")
        assert re.fullmatch(r"[A-Z]{3}", metadata["currency"])
        assert metadata["quantity_kg"] > 0
        assert metadata["min_temp_c"] <= metadata["max_temp_c"]
        assert 0 < metadata["max_humidity_pct"] <= 100
        assert metadata["max_vibration_g"] > 0
        assert metadata["contract_price_per_kg"] >= 0
        assert metadata["logistics_cost"] >= 0
