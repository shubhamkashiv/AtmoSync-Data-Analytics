"""Create the AtmoSync shipment and climate dashboard from Snowflake views."""

from __future__ import annotations

import json
import os
import uuid
from copy import deepcopy

from superset.app import create_app


app = create_app()

with app.app_context():
    from superset.connectors.sqla.models import SqlaTable
    from superset.extensions import db
    from superset.models.core import Database
    from superset.models.dashboard import Dashboard
    from superset.models.slice import Slice

    database = (
        db.session.query(Database)
        .filter_by(database_name="AtmoSync Snowflake")
        .one_or_none()
    )
    if database is None:
        raise RuntimeError("Register the AtmoSync Snowflake connection first")

    datasets = {
        dataset.table_name: dataset
        for dataset in db.session.query(SqlaTable)
        .filter_by(database_id=database.id, schema="ANALYTICS")
        .all()
    }
    required = {
        "CITY_WEATHER_SUMMARY",
        "COUNTRY_WEATHER_SUMMARY",
        "SHIPMENT_OVERVIEW",
        "SHIPMENT_RISK_SUMMARY",
        "SHIPMENT_ZONE_SUMMARY",
    }
    missing = sorted(required.difference(datasets))
    if missing:
        raise RuntimeError(f"Missing Snowflake datasets: {', '.join(missing)}")

    def upsert_virtual_dataset(name: str, sql: str) -> SqlaTable:
        dataset = (
            db.session.query(SqlaTable)
            .filter_by(database_id=database.id, schema="ANALYTICS", table_name=name)
            .one_or_none()
        )
        if dataset is None:
            dataset = SqlaTable(
                table_name=name,
                schema="ANALYTICS",
                database=database,
                is_sqllab_view=True,
            )
            db.session.add(dataset)
            db.session.flush()
        refresh_metadata = dataset.sql != sql or not dataset.columns
        dataset.sql = sql
        dataset.is_sqllab_view = True
        if refresh_metadata:
            dataset.fetch_metadata()
        db.session.flush()
        datasets[name] = dataset
        return dataset

    risk_sql = """
SELECT
    COALESCE(TO_VARCHAR("RISK_LEVEL"), 'Unclassified') AS "RISK_BAND",
    "TOTAL_RECORDS",
    "PERCENTAGE",
    "FAIL_SAFE_COUNT",
    "GUARDRAIL_COUNT"
FROM "ATMOSYNC_DB"."ANALYTICS"."SHIPMENT_RISK_SUMMARY"
""".strip()
    upsert_virtual_dataset("DASHBOARD_SHIPMENT_RISK", risk_sql)

    zone_columns = [
        ("Front / top", "FRONT_TOP_AVG"),
        ("Front / middle", "FRONT_MIDDLE_AVG"),
        ("Front / bottom", "FRONT_BOTTOM_AVG"),
        ("Middle / top", "MIDDLE_TOP_AVG"),
        ("Middle / middle", "MIDDLE_MIDDLE_AVG"),
        ("Middle / bottom", "MIDDLE_BOTTOM_AVG"),
        ("Rear / top", "REAR_TOP_AVG"),
        ("Rear / middle", "REAR_MIDDLE_AVG"),
        ("Rear / bottom", "REAR_BOTTOM_AVG"),
    ]
    zone_sql = "\nUNION ALL\n".join(
        "SELECT "
        f"'{label}' AS \"ZONE_LABEL\", "
        f'"{column}" AS "AVERAGE_READING" '
        'FROM "ATMOSYNC_DB"."ANALYTICS"."SHIPMENT_ZONE_SUMMARY"'
        for label, column in zone_columns
    )
    upsert_virtual_dataset("DASHBOARD_SENSOR_ZONES", zone_sql)

    quality_sql = "\nUNION ALL\n".join(
        "SELECT "
        f"'{label}' AS \"QUALITY_METRIC\", "
        f'"{column}" AS "RECORD_COUNT" '
        'FROM "ATMOSYNC_DB"."ANALYTICS"."SHIPMENT_OVERVIEW"'
        for label, column in [
            ("Total records", "TOTAL_RECORDS"),
            ("Trainable", "TRAINABLE_RECORDS"),
            ("Incomplete", "INCOMPLETE_RECORDS"),
            ("Fail-safe", "FAIL_SAFE_RECORDS"),
            ("Guardrail", "GUARDRAIL_RECORDS"),
        ]
    )
    upsert_virtual_dataset("DASHBOARD_SHIPMENT_QUALITY", quality_sql)

    temperature_sql = "\nUNION ALL\n".join(
        "SELECT "
        f'"COUNTRY", \'{label}\' AS "TEMPERATURE_RANGE", '
        f'"{column}" AS "AVERAGE_TEMPERATURE" '
        'FROM "ATMOSYNC_DB"."ANALYTICS"."COUNTRY_WEATHER_SUMMARY"'
        for label, column in [
            ("Average minimum", "AVG_MIN_TEMP"),
            ("Average", "AVG_TEMPERATURE"),
            ("Average maximum", "AVG_MAX_TEMP"),
        ]
    )
    upsert_virtual_dataset("DASHBOARD_COUNTRY_TEMPERATURE", temperature_sql)

    def column_meta(dataset_name: str, column_name: str) -> dict:
        column = next(
            (
                item
                for item in datasets[dataset_name].columns
                if item.column_name == column_name
            ),
            None,
        )
        if column is None:
            raise RuntimeError(f"{dataset_name} does not have column {column_name}")
        generic = getattr(column.type_generic, "value", column.type_generic)
        return {
            "advanced_data_type": column.advanced_data_type,
            "certification_details": column.certification_details,
            "certified_by": column.certified_by,
            "column_name": column.column_name,
            "description": column.description,
            "expression": column.expression,
            "filterable": bool(column.filterable),
            "groupby": bool(column.groupby),
            "id": int(column.id),
            "is_certified": bool(column.is_certified),
            "is_dttm": bool(column.is_dttm),
            "python_date_format": column.python_date_format,
            "type": column.type,
            "type_generic": generic,
            "uuid": str(column.uuid),
            "verbose_name": column.verbose_name,
            "warning_markdown": column.warning_markdown,
        }

    def metric(dataset_name: str, column_name: str, aggregate: str, label: str) -> dict:
        return {
            "expressionType": "SIMPLE",
            "column": column_meta(dataset_name, column_name),
            "aggregate": aggregate,
            "sqlExpression": None,
            "datasourceWarning": False,
            "hasCustomLabel": True,
            "label": label,
            "optionName": f"metric_{uuid.uuid4().hex[:16]}",
        }

    specs: list[dict] = []
    big_template = {
        "adhoc_filters": [],
        "extra_form_data": {},
        "show_metric_name": False,
        "y_axis_format": "SMART_NUMBER",
    }
    bar_template = {
        "adhoc_filters": [],
        "extra_form_data": {},
        "groupby": [],
        "metrics": [],
        "order_desc": True,
        "row_limit": 50,
        "show_legend": False,
        "time_range": "No filter",
    }
    table_template = {
        "adhoc_filters": [],
        "all_columns": [],
        "extra_form_data": {},
        "groupby": [],
        "metrics": [],
        "query_mode": "raw",
        "row_limit": 500,
    }

    def add_spec(
        name: str,
        dataset_name: str,
        viz_type: str,
        form: dict,
        row: int,
        width: int,
        description: str,
    ) -> None:
        form["datasource"] = f'{datasets[dataset_name].id}__table'
        form["viz_type"] = viz_type
        specs.append(
            {
                "name": name,
                "dataset": dataset_name,
                "viz_type": viz_type,
                "form": form,
                "row": row,
                "width": width,
                "description": description,
            }
        )

    def add_big_number(name: str, field: str, label: str, row: int = 0) -> None:
        form = deepcopy(big_template)
        form.update(
            {
                "metric": metric("SHIPMENT_OVERVIEW", field, "MAX", label),
                "show_metric_name": False,
                "extra_form_data": {},
            }
        )
        add_spec(
            name,
            "SHIPMENT_OVERVIEW",
            "big_number_total",
            form,
            row,
            3,
            f"{label} from the one-row shipment summary.",
        )

    def add_bar(
        name: str,
        dataset_name: str,
        dimension: str,
        metrics: list[dict],
        row: int,
        width: int = 6,
        description: str = "",
    ) -> None:
        form = deepcopy(bar_template)
        form.update(
            {
                "x_axis": dimension,
                "xAxisForceCategorical": True,
                "metrics": metrics,
                "groupby": [],
                "row_limit": 50,
                "order_desc": True,
                "orientation": "horizontal",
                "color_scheme": "supersetColors",
                "show_legend": len(metrics) > 1,
                "extra_form_data": {},
                "time_range": "No filter",
            }
        )
        add_spec(name, dataset_name, "echarts_timeseries_bar", form, row, width, description)

    def add_table(
        name: str,
        dataset_name: str,
        fields: list[str],
        row: int,
        description: str,
        width: int = 12,
    ) -> None:
        form = deepcopy(table_template)
        form.update(
            {
                "all_columns": fields,
                "groupby": [],
                "metrics": [],
                "query_mode": "raw",
                "row_limit": 20,
                "server_page_length": 10,
                "server_pagination": True,
                "include_search": True,
                "allow_render_html": False,
                "allow_rearrange_columns": True,
                "order_by_cols": [],
                "extra_form_data": {},
            }
        )
        add_spec(name, dataset_name, "table", form, row, width, description)

    add_big_number("Shipments in scope", "UNIQUE_SHIPMENTS", "Shipments")
    add_bar(
        "Shipment record quality counts",
        "DASHBOARD_SHIPMENT_QUALITY",
        "QUALITY_METRIC",
        [
            metric(
                "DASHBOARD_SHIPMENT_QUALITY",
                "RECORD_COUNT",
                "MAX",
                "Records",
            )
        ],
        0,
        width=9,
        description="Counts reported by the shipment overview. Source categories are shown separately and can overlap.",
    )

    risk_count_metric = metric(
        "DASHBOARD_SHIPMENT_RISK", "TOTAL_RECORDS", "SUM", "Records"
    )
    pie_form = {
        "groupby": ["RISK_BAND"],
        "metric": risk_count_metric,
        "adhoc_filters": [],
        "show_labels": True,
        "label_type": "key_percent",
        "show_legend": True,
        "legendType": "scroll",
        "legendOrientation": "right",
        "number_format": "SMART_NUMBER",
        "donut": True,
        "show_total": True,
        "color_scheme": "supersetColors",
        "extra_form_data": {},
    }
    add_spec(
        "Records by risk level",
        "DASHBOARD_SHIPMENT_RISK",
        "pie",
        pie_form,
        1,
        6,
        "Record mix by source risk code. Missing risk codes are shown as unclassified.",
    )
    heatmap_form = {
        "x_axis": "TEMPERATURE_RANGE",
        "y_axis": "COUNTRY",
        "metric": metric(
            "DASHBOARD_COUNTRY_TEMPERATURE",
            "AVERAGE_TEMPERATURE",
            "MAX",
            "Average temperature",
        ),
        "adhoc_filters": [],
        "row_limit": 50,
        "linear_color_scheme": "blue_white_yellow",
        "normalize_across": "heatmap",
        "show_legend": True,
        "extra_form_data": {},
    }
    add_spec(
        "Temperature range by country",
        "DASHBOARD_COUNTRY_TEMPERATURE",
        "heatmap_v2",
        heatmap_form,
        2,
        6,
        "Compares the supplied average minimum, average, and average maximum temperatures across country codes.",
    )
    bubble_form = {
        "series": "COUNTRY",
        "entity": "CITY",
        "x": metric(
            "CITY_WEATHER_SUMMARY", "AVG_TEMPERATURE", "AVG", "Average temperature"
        ),
        "y": metric(
            "CITY_WEATHER_SUMMARY", "AVG_RAINFALL", "AVG", "Average rainfall"
        ),
        "size": metric(
            "CITY_WEATHER_SUMMARY", "AVG_WIND_SPEED", "AVG", "Average wind speed"
        ),
        "row_limit": 100,
        "max_bubble_size": "25",
        "opacity": 0.72,
        "color_scheme": "supersetColors",
        "extra_form_data": {},
    }
    add_spec(
        "City temperature, rainfall and wind",
        "CITY_WEATHER_SUMMARY",
        "bubble_v2",
        bubble_form,
        2,
        6,
        "Each bubble is a city: average temperature is compared with rainfall, bubble size reflects wind speed, and color separates countries.",
    )
    add_bar(
        "Average reading by cargo zone",
        "DASHBOARD_SENSOR_ZONES",
        "ZONE_LABEL",
        [
            metric(
                "DASHBOARD_SENSOR_ZONES",
                "AVERAGE_READING",
                "MAX",
                "Average reading",
            )
        ],
        3,
        description="The wide zone summary is reshaped into nine labeled cargo positions. The source does not specify a measurement unit.",
    )
    treemap_form = {
        "groupby": ["COUNTRY"],
        "metric": metric(
            "COUNTRY_WEATHER_SUMMARY",
            "TOTAL_RECORDS",
            "SUM",
            "Weather records",
        ),
        "adhoc_filters": [],
        "row_limit": 20,
        "sort_by_metric": True,
        "color_scheme": "supersetColors",
        "show_labels": True,
        "show_upper_labels": True,
        "label_type": "key_value",
        "number_format": "SMART_NUMBER",
        "extra_form_data": {},
    }
    add_spec(
        "Weather records by country",
        "COUNTRY_WEATHER_SUMMARY",
        "treemap_v2",
        treemap_form,
        3,
        6,
        "Area shows the share of aggregated weather records by country code.",
    )
    add_table(
        "Shipment risk details",
        "DASHBOARD_SHIPMENT_RISK",
        [
            "RISK_BAND",
            "TOTAL_RECORDS",
            "PERCENTAGE",
            "FAIL_SAFE_COUNT",
            "GUARDRAIL_COUNT",
        ],
        1,
        "Risk summary detail, including rows with no supplied risk code.",
        width=6,
    )
    dashboard_title = "Shipment & Climate Overview"
    dashboard_slug = "shipment-climate-overview"
    dashboard_description = (
        "A read-only view of shipment coverage, risk composition, cargo-zone "
        "averages, and regional weather summaries. The source views are "
        "pre-aggregated and contain no event timestamps, container IDs, market "
        "prices, or reroute recommendations."
    )
    dashboard = (
        db.session.query(Dashboard).filter_by(slug=dashboard_slug).one_or_none()
        or db.session.query(Dashboard)
        .filter_by(dashboard_title=dashboard_title)
        .one_or_none()
    )
    if dashboard is None:
        dashboard = Dashboard(
            dashboard_title=dashboard_title,
            slug=dashboard_slug,
            published=True,
            description=dashboard_description,
        )
        db.session.add(dashboard)
        db.session.flush()
    else:
        dashboard.dashboard_title = dashboard_title
        dashboard.slug = dashboard_slug
        dashboard.description = dashboard_description
        dashboard.published = True

    admin = app.appbuilder.sm.find_user(
        username=os.getenv("SUPERSET_ADMIN_USERNAME", "admin")
    )
    if admin:
        dashboard.created_by_fk = dashboard.created_by_fk or admin.id
        dashboard.owners = [admin]

    chart_ids: list[int] = []
    charts_for_dashboard = []
    chart_configuration = {}
    rows: dict[int, list[dict]] = {}
    color_map = {
        "0.0": "#3C8D7B",
        "1.0": "#E3A640",
        "2.0": "#C9564F",
        "Unclassified": "#8796A5",
    }
    for spec in specs:
        form = deepcopy(spec["form"])
        form["dashboards"] = [dashboard.id]
        chart = (
            db.session.query(Slice)
            .filter_by(slice_name=spec["name"])
            .one_or_none()
        )
        if chart is None:
            chart = Slice(
                slice_name=spec["name"],
                datasource_id=datasets[spec["dataset"]].id,
                datasource_type="table",
                viz_type=spec["viz_type"],
                uuid=uuid.uuid4(),
            )
            if admin:
                chart.created_by_fk = admin.id
        chart.datasource_id = datasets[spec["dataset"]].id
        chart.datasource_type = "table"
        chart.datasource_name = spec["dataset"]
        chart.viz_type = spec["viz_type"]
        chart.params = json.dumps(form, separators=(",", ":"), default=str)
        chart.query_context = None
        chart.description = spec["description"]
        chart.table = datasets[spec["dataset"]]
        chart.dashboards = [dashboard]
        if admin:
            chart.owners = [admin]
        db.session.add(chart)
        db.session.flush()

        chart_node_id = f"CHART-{uuid.uuid4().hex[:16]}"
        rows.setdefault(spec["row"], []).append(
            {"id": chart_node_id, "chart": chart, "width": spec["width"]}
        )
        chart_ids.append(chart.id)
        charts_for_dashboard.append(chart)
        chart_configuration[str(chart.id)] = {
            "id": chart.id,
            "crossFilters": {"scope": "global", "chartsInScope": []},
        }

    position = {
        "DASHBOARD_VERSION_KEY": "v2",
        "ROOT_ID": {"children": ["GRID_ID"], "id": "ROOT_ID", "type": "ROOT"},
        "GRID_ID": {
            "children": [],
            "id": "GRID_ID",
            "parents": ["ROOT_ID"],
            "type": "GRID",
        },
        "HEADER_ID": {
            "id": "HEADER_ID",
            "meta": {"text": dashboard_title},
            "type": "HEADER",
        },
    }
    for row_number in sorted(rows):
        row_id = f"ROW-{uuid.uuid4().hex[:16]}"
        position["GRID_ID"]["children"].append(row_id)
        children = []
        for item in rows[row_number]:
            chart = item["chart"]
            children.append(item["id"])
            position[item["id"]] = {
                "children": [],
                "id": item["id"],
                "meta": {
                    "chartId": chart.id,
                    "height": 50,
                    "sliceName": chart.slice_name,
                    "uuid": str(chart.uuid),
                    "width": item["width"],
                },
                "parents": ["ROOT_ID", "GRID_ID", row_id],
                "type": "CHART",
            }
        position[row_id] = {
            "children": children,
            "id": row_id,
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
            "parents": ["ROOT_ID", "GRID_ID"],
            "type": "ROW",
        }

    dashboard.slices = charts_for_dashboard
    dashboard.position_json = json.dumps(position, separators=(",", ":"))
    dashboard.css = """
.dashboard { background: #F4F7F8; }
.dashboard-content { background: #F4F7F8; }
.dashboard-component-chart-holder { background: #FFFFFF; border: 1px solid #DDE6E8; border-radius: 12px; box-shadow: 0 2px 8px rgba(20,43,61,.05); overflow: hidden; }
.dashboard-header { background: #173B46; color: #FFFFFF; }
"""
    dashboard.json_metadata = json.dumps(
        {
            "chart_configuration": chart_configuration,
            "global_chart_configuration": {
                "scope": {"rootPath": ["ROOT_ID"], "excluded": []},
                "chartsInScope": chart_ids,
            },
            "native_filter_configuration": [],
            "chart_customization_config": [],
            "map_label_colors": color_map,
            "color_scheme": "",
            "color_scheme_domain": [],
            "expanded_slices": {},
            "label_colors": {},
            "shared_label_colors": list(color_map),
            "timed_refresh_immune_slices": [],
            "cross_filters_enabled": False,
            "default_filters": "{}",
            "refresh_frequency": 0,
        },
        separators=(",", ":"),
    )
    db.session.add(dashboard)
    db.session.commit()

    print(
        json.dumps(
            {
                "dashboard": dashboard.dashboard_title,
                "slug": dashboard.slug,
                "charts": len(charts_for_dashboard),
                "source_views": sorted(required),
                "dashboard_url": f"/superset/dashboard/{dashboard.slug}/",
            },
            indent=2,
        )
    )
