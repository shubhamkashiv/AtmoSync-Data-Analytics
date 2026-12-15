import csv

import pytest

from pipeline.agmarknet_client import (
    AgmarknetClientError,
    load_agmarknet_csv_as_quotes,
)


def test_load_agmarknet_csv_as_quotes(tmp_path):
    csv_file = tmp_path / "agmarknet.csv"
    fields = [
        "Arrival_Date", "Commodity", "Commodity_Code", "District",
        "Grade", "Market", "Max_Price", "Min_Price",
        "Modal_Price", "State", "Variety",
    ]
    row = {
        "Arrival_Date": "07/12/2026",
        "Commodity": "Green Chilli",
        "Commodity_Code": "87",
        "District": "Indore",
        "Grade": "FAQ",
        "Market": "Sanwer(F&V) APMC",
        "Max_Price": "4000",
        "Min_Price": "3000",
        "Modal_Price": "3500",
        "State": "Madhya Pradesh",
        "Variety": "Green Chilly",
    }
    with csv_file.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerow(row)

    quotes = load_agmarknet_csv_as_quotes(csv_file)

    assert len(quotes) == 1
    assert quotes[0]["product"] == "Green Chilli"
    assert quotes[0]["market"] == (
        "Sanwer(F&V) APMC, Indore, Madhya Pradesh"
    )
    assert quotes[0]["price_per_unit"] == 3500.0
    assert quotes[0]["currency"] == "INR"
    assert quotes[0]["unit"] == "quintal"
    assert quotes[0]["is_synthetic"] is False
    assert quotes[0]["source"] == "Agmarknet data.gov.in"


def test_load_agmarknet_csv_rejects_missing_columns(tmp_path):
    csv_file = tmp_path / "invalid.csv"
    csv_file.write_text("Commodity,Market\nTomato,Indore\n")

    with pytest.raises(AgmarknetClientError, match="missing columns"):
        load_agmarknet_csv_as_quotes(csv_file)


def test_load_agmarknet_csv_rejects_missing_file(tmp_path):
    with pytest.raises(AgmarknetClientError, match="Unable to read"):
        load_agmarknet_csv_as_quotes(tmp_path / "missing.csv")
