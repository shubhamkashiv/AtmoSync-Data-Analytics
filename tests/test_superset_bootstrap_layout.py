import importlib.util
import json
from pathlib import Path


BOOTSTRAP_PATH = (
    Path(__file__).resolve().parents[1] / "superset" / "bootstrap.py"
)
spec = importlib.util.spec_from_file_location(
    "atmosync_superset_bootstrap", BOOTSTRAP_PATH
)
bootstrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)


def test_fresh_dashboard_layout_includes_superset_row_metadata():
    layout = bootstrap._dashboard_layout(
        7, "AtmoSync Current Container Monitoring", "chart-uuid"
    )

    assert layout["ROW-1"]["meta"] == {}
    assert layout["CHART-1"]["meta"]["chartId"] == 7
    assert layout["CHART-1"]["meta"]["uuid"] == "chart-uuid"


def test_existing_layout_adds_chart_without_replacing_other_content():
    layout = bootstrap._dashboard_layout(7, "Existing chart", "existing-uuid")
    layout["ROW-1"]["children"].append("CHART-2")
    layout["CHART-2"] = {
        "id": "CHART-2",
        "type": "CHART",
        "parents": ["ROOT_ID", "GRID_ID", "ROW-1"],
        "meta": {"chartId": 8, "sliceName": "Keep me"},
    }
    original_metadata = layout["CHART-2"]["meta"].copy()

    updated = bootstrap._append_chart_to_dashboard(
        json.dumps(layout), 9, "Managed chart", "managed-uuid"
    )

    assert updated["CHART-2"]["meta"] == original_metadata
    assert updated["ROW-1"]["meta"] == {}
    assert updated["CHART-ATMOSYNC-MONITOR"]["meta"]["chartId"] == 9


def test_existing_chart_layout_is_idempotent():
    layout = bootstrap._dashboard_layout(9, "Managed chart", "managed-uuid")

    updated = bootstrap._append_chart_to_dashboard(
        json.dumps(layout), 9, "Managed chart", "managed-uuid"
    )

    assert updated == layout


class FakeResponse:
    def __init__(self, result):
        self.status_code = 200
        self.result = result

    def get_json(self, silent=False):
        return {"result": self.result}


class FakeSupersetApiClient:
    def __init__(self):
        self.objects = {"dataset": [], "chart": [], "dashboard": []}
        self.create_counts = {"dataset": 0, "chart": 0, "dashboard": 0}

    def open(self, endpoint, method, headers, json=None):
        del headers
        path = endpoint.split("?", 1)[0].rstrip("/")
        parts = path.split("/")
        kind = parts[-2] if parts[-1].isdigit() else parts[-1]
        if parts[-1].isdigit() and kind == "dashboard" and method == "GET":
            dashboard_id = int(parts[-1])
            return FakeResponse(
                next(
                    item
                    for item in self.objects["dashboard"]
                    if item["id"] == dashboard_id
                )
            )
        if kind in self.objects and method == "GET":
            return FakeResponse(self.objects[kind])
        if kind in self.objects and method == "POST":
            self.create_counts[kind] += 1
            if kind == "dataset":
                result = {
                    **json,
                    "id": 1,
                    "database": {"id": json["database"]},
                }
            elif kind == "chart":
                result = {
                    **json,
                    "id": 1,
                    "uuid": "chart-uuid",
                    "dashboards": [],
                }
            else:
                result = {"id": 1, **json}
            self.objects[kind].append(result)
            return FakeResponse(result)
        if kind == "chart" and method == "PUT":
            chart_id = int(parts[-1])
            chart = next(
                item for item in self.objects["chart"] if item["id"] == chart_id
            )
            chart["dashboards"] = [{"id": item} for item in json["dashboards"]]
            return FakeResponse(chart)
        if kind == "dashboard" and method == "PUT":
            dashboard_id = int(parts[-1])
            dashboard = next(
                item
                for item in self.objects["dashboard"]
                if item["id"] == dashboard_id
            )
            dashboard.update(json)
            return FakeResponse(dashboard)
        raise AssertionError("Unexpected Superset API request: {} {}".format(
            method, endpoint
        ))


def test_fresh_superset_bootstrap_creates_objects_once():
    client = FakeSupersetApiClient()

    bootstrap._seed_dashboard(client, "test-token", "csrf-token", 5)
    bootstrap._seed_dashboard(client, "test-token", "csrf-token", 5)

    assert client.create_counts == {"dataset": 1, "chart": 1, "dashboard": 1}
    dashboard = client.objects["dashboard"][0]
    layout = json.loads(dashboard["position_json"])
    assert dashboard["published"] is True
    assert layout["ROW-1"]["meta"] == {}
    assert layout["CHART-1"]["meta"]["chartId"] == 1
    assert client.objects["chart"][0]["dashboards"] == [{"id": 1}]


def test_existing_chart_keeps_other_dashboard_associations():
    client = FakeSupersetApiClient()
    client.objects["dataset"] = [
        {
            "id": 4,
            "table_name": bootstrap.DATASET_NAME,
            "schema": "public",
            "database": {"id": 5},
        }
    ]
    client.objects["chart"] = [
        {
            "id": 6,
            "slice_name": bootstrap.CHART_NAME,
            "datasource_id": 4,
            "datasource_type": "table",
            "uuid": "existing-chart-uuid",
            "dashboards": [{"id": 81}, {"id": 82}],
        }
    ]
    client.objects["dashboard"] = [
        {
            "id": 9,
            "dashboard_title": bootstrap.DASHBOARD_NAME,
            "published": True,
            "position_json": json.dumps(
                bootstrap._dashboard_layout(7, "Existing chart", "other-uuid")
            ),
        }
    ]

    bootstrap._seed_dashboard(client, "test-token", "csrf-token", 5)

    assert client.objects["chart"][0]["dashboards"] == [
        {"id": 81},
        {"id": 82},
        {"id": 9},
    ]
