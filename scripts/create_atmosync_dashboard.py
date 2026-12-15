"""Build the single AtmoSync command-center dashboard in Superset.

Run from the Superset container after registering the available data sources.
Operational marts and the two Kaggle context tables are optional so the same
dashboard remains usable while a data source is being provisioned.
"""

from __future__ import annotations

import json
import os
import uuid
from copy import deepcopy

from sqlalchemy import text

from superset.app import create_app


app = create_app()

with app.app_context():
    from superset.connectors.sqla.models import SqlaTable
    from superset.extensions import db
    from superset.models.core import Database
    from superset.models.dashboard import Dashboard
    from superset.models.slice import Slice

    snowflake_db = (
        db.session.query(Database)
        .filter_by(database_name="AtmoSync Snowflake")
        .one_or_none()
    )
    if snowflake_db is None:
        raise RuntimeError("Register the AtmoSync Snowflake connection first")

    datasets: dict[str, SqlaTable] = {}
    snowflake_datasets = {
        row.table_name: row
        for row in db.session.query(SqlaTable)
        .filter_by(database_id=snowflake_db.id, schema="ANALYTICS")
        .all()
    }
    datasets.update(snowflake_datasets)

    required_snowflake = {
        "CITY_WEATHER_SUMMARY",
        "COUNTRY_WEATHER_SUMMARY",
        "SHIPMENT_OVERVIEW",
        "SHIPMENT_RISK_SUMMARY",
        "SHIPMENT_ZONE_SUMMARY",
    }
    missing = sorted(required_snowflake.difference(snowflake_datasets))
    if missing:
        raise RuntimeError(f"Missing Snowflake datasets: {', '.join(missing)}")

    iot_db = (
        db.session.query(Database)
        .filter_by(database_name="AtmoSync IoT Marts")
        .one_or_none()
    )
    if iot_db is None:
        iot_db = (
            db.session.query(Database)
            .filter_by(database_name="AtmoSync PostgreSQL (read-only)")
            .one_or_none()
        )
    iot_datasets: dict[str, SqlaTable] = {}
    if iot_db is not None:
        iot_datasets = {
            row.table_name: row
            for row in db.session.query(SqlaTable)
            .filter_by(database_id=iot_db.id, schema="public")
            .all()
        }
        datasets.update(iot_datasets)

    kaggle_weather_name = "KAGGLE_CITY_WEATHER_DAILY"
    kaggle_avocado_name = "KAGGLE_AVOCADO_PRICES"

    def upsert_virtual_dataset(
        database: Database, schema: str, name: str, sql: str
    ) -> SqlaTable:
        dataset = (
            db.session.query(SqlaTable)
            .filter_by(database_id=database.id, schema=schema, table_name=name)
            .one_or_none()
        )
        if dataset is None:
            dataset = SqlaTable(
                table_name=name,
                schema=schema,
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
        return dataset

    # The shared pipeline branch exposes only this latest-reading view to its
    # read-only Superset role. Keep it separate from the richer MART_* contract:
    # it has no thresholds, risk score, shipment state, finance, or history.
    team_live_source = iot_datasets.get("mart_live_monitoring")
    team_live_columns = (
        {column.column_name.lower() for column in team_live_source.columns}
        if team_live_source is not None
        else set()
    )
    team_live_dataset = None
    if {
        "container_id",
        "last_reading_at",
        "operational_status",
        "temperature_c",
        "humidity_pct",
        "vibration_g",
    }.issubset(team_live_columns):
        team_live_sql = """
SELECT
    container_id,
    product,
    origin,
    destination,
    latest_event_id,
    last_reading_at,
    temperature_c,
    humidity_pct,
    vibration_g,
    operational_status,
    CASE
        WHEN last_reading_at IS NULL THEN NULL
        ELSE GREATEST(
            EXTRACT(EPOCH FROM (CURRENT_TIMESTAMP - last_reading_at)), 0
        )::DOUBLE PRECISION
    END AS sensor_age_seconds
FROM public.mart_live_monitoring
""".strip()
        team_live_dataset = upsert_virtual_dataset(
            iot_db, "public", "DASHBOARD_TEAM_LIVE_MONITORING", team_live_sql
        )
        datasets["DASHBOARD_TEAM_LIVE_MONITORING"] = team_live_dataset

    risk_sql = """
SELECT
    COALESCE(TO_VARCHAR(\"RISK_LEVEL\"), 'Unclassified') AS \"RISK_BAND\",
    \"TOTAL_RECORDS\",
    \"PERCENTAGE\",
    \"FAIL_SAFE_COUNT\",
    \"GUARDRAIL_COUNT\"
FROM \"ATMOSYNC_DB\".\"ANALYTICS\".\"SHIPMENT_RISK_SUMMARY\"
""".strip()
    datasets["DASHBOARD_SHIPMENT_RISK"] = upsert_virtual_dataset(
        snowflake_db, "ANALYTICS", "DASHBOARD_SHIPMENT_RISK", risk_sql
    )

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
    datasets["DASHBOARD_SENSOR_ZONES"] = upsert_virtual_dataset(
        snowflake_db, "ANALYTICS", "DASHBOARD_SENSOR_ZONES", zone_sql
    )

    quality_columns = [
        ("Total records", "TOTAL_RECORDS"),
        ("Trainable", "TRAINABLE_RECORDS"),
        ("Incomplete", "INCOMPLETE_RECORDS"),
        ("Fail-safe", "FAIL_SAFE_RECORDS"),
        ("Guardrail", "GUARDRAIL_RECORDS"),
    ]
    quality_sql = "\nUNION ALL\n".join(
        "SELECT "
        f"'{label}' AS \"QUALITY_METRIC\", "
        f'"{column}" AS "RECORD_COUNT" '
        'FROM "ATMOSYNC_DB"."ANALYTICS"."SHIPMENT_OVERVIEW"'
        for label, column in quality_columns
    )
    datasets["DASHBOARD_SHIPMENT_QUALITY"] = upsert_virtual_dataset(
        snowflake_db, "ANALYTICS", "DASHBOARD_SHIPMENT_QUALITY", quality_sql
    )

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
    datasets["DASHBOARD_COUNTRY_TEMPERATURE"] = upsert_virtual_dataset(
        snowflake_db,
        "ANALYTICS",
        "DASHBOARD_COUNTRY_TEMPERATURE",
        temperature_sql,
    )

    kaggle_weather = snowflake_datasets.get(kaggle_weather_name)
    if kaggle_weather is not None:
        anomaly_sql = f"""
WITH city_month AS (
    SELECT
        \"CITY\",
        DATE_TRUNC('MONTH', \"OBSERVATION_DATE\")::DATE AS \"OBSERVATION_MONTH\",
        AVG(\"AVG_TEMP_C\") AS \"AVG_TEMP_C\"
    FROM \"ATMOSYNC_DB\".\"ANALYTICS\".\"{kaggle_weather_name}\"
    WHERE \"AVG_TEMP_C\" IS NOT NULL
    GROUP BY 1, 2
), baseline AS (
    SELECT \"CITY\", AVG(\"AVG_TEMP_C\") AS \"BASELINE_TEMP_C\"
    FROM city_month
    GROUP BY 1
)
SELECT
    m.\"CITY\",
    m.\"OBSERVATION_MONTH\",
    m.\"AVG_TEMP_C\",
    b.\"BASELINE_TEMP_C\",
    m.\"AVG_TEMP_C\" - b.\"BASELINE_TEMP_C\" AS \"TEMP_ANOMALY_C\"
FROM city_month m
JOIN baseline b USING (\"CITY\")
""".strip()
        datasets["DASHBOARD_KAGGLE_WEATHER_ANOMALY"] = upsert_virtual_dataset(
            snowflake_db, "ANALYTICS", "DASHBOARD_KAGGLE_WEATHER_ANOMALY", anomaly_sql
        )

    iot_kpis = None
    if iot_db and {"MART_LIVE_MONITORING", "MART_EXECUTIVE_OVERVIEW"}.issubset(
        iot_datasets
    ):
        kpi_sql = """
SELECT
    COUNT(*) FILTER (WHERE container_status = 'in_transit')::BIGINT AS \"ACTIVE_CONTAINERS\",
    COALESCE(ROUND(
        100.0 * COUNT(*) FILTER (
            WHERE container_status = 'in_transit' AND health_status = 'healthy'
        ) / NULLIF(COUNT(*) FILTER (WHERE container_status = 'in_transit'), 0),
        1
    ), 0) AS \"HEALTHY_CONTAINER_PCT\",
    COUNT(*) FILTER (
        WHERE container_status = 'in_transit' AND risk_score >= 35
    )::BIGINT AS \"HIGH_RISK_CONTAINERS\",
    COUNT(*) FILTER (
        WHERE container_status = 'in_transit' AND risk_score >= 70
    )::BIGINT AS \"CRITICAL_CONTAINERS\",
    COALESCE(SUM(open_alert_count), 0)::BIGINT AS \"OPEN_ALERTS\"
FROM public."MART_LIVE_MONITORING"
""".strip()
        iot_kpis = upsert_virtual_dataset(
            iot_db, "public", "DASHBOARD_EXECUTIVE_KPIS", kpi_sql
        )
        datasets["DASHBOARD_EXECUTIVE_KPIS"] = iot_kpis

    def column_meta(dataset_name: str, column_name: str) -> dict:
        dataset = datasets.get(dataset_name)
        if dataset is None:
            raise RuntimeError(f"Dataset {dataset_name} is unavailable")
        column = next(
            (item for item in dataset.columns if item.column_name == column_name), None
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

    def metric(dataset_name: str, field: str, aggregate: str, label: str) -> dict:
        return {
            "expressionType": "SIMPLE",
            "column": column_meta(dataset_name, field),
            "aggregate": aggregate,
            "sqlExpression": None,
            "datasourceWarning": False,
            "hasCustomLabel": True,
            "label": label,
            "optionName": f"metric_{uuid.uuid4().hex[:16]}",
        }

    def equality_filter(field: str, value: str) -> list[dict]:
        return [
            {
                "clause": "WHERE",
                "subject": field,
                "operator": "==",
                "comparator": value,
                "expressionType": "SIMPLE",
                "filterOptionName": f"filter_{uuid.uuid4().hex[:12]}",
            }
        ]

    def time_filter(field: str, value: str) -> list[dict]:
        return [
            {
                "clause": "WHERE",
                "subject": field,
                "operator": "TEMPORAL_RANGE",
                "comparator": value,
                "expressionType": "SIMPLE",
                "filterOptionName": f"time_{uuid.uuid4().hex[:12]}",
            }
        ]

    sections = [
        {
            "key": "executive",
            "title": "01 · Executive Overview",
            "intro": "Fleet health and financial opportunity, with each currency shown on its own scale.",
            "missing": "Connect AtmoSync operational marts to show fleet metrics.",
        },
        {
            "key": "climate",
            "title": "02 · Micro-Climate Monitoring",
            "intro": "Container sensor history is separated from historical ambient city weather.",
            "missing": "Container sensor readings require an operational source; historical city context appears after the Kaggle tables are loaded.",
        },
        {
            "key": "health",
            "title": "03 · Container Health & Spoilage Risk",
            "intro": "Risk is based on configured sensor thresholds. This project does not contain a validated shelf-life model.",
            "missing": "Container-level health and risk require threshold and risk fields from an operational source.",
        },
        {
            "key": "arbitrage",
            "title": "04 · Arbitrage & Market Opportunities",
            "intro": "Container opportunity estimates use matched quotes and logistics costs. Kaggle retail prices remain a separate historical benchmark.",
            "missing": "Container opportunities require matched finance data; the historical avocado benchmark appears after the Kaggle table is loaded.",
        },
        {
            "key": "operations",
            "title": "05 · Operational Monitoring & Alerts",
            "intro": "Sensor freshness and persisted readings show data recency; Kafka lag is not persisted as a queryable history.",
            "missing": "Operational panels require readable latest sensor data.",
        },
    ]
    specs: list[dict] = []
    next_rows = {section["key"]: 0 for section in sections}
    row_widths = {section["key"]: 0 for section in sections}

    def add_spec(
        section: str,
        name: str,
        dataset_name: str,
        viz_type: str,
        form: dict,
        width: int,
        description: str,
        height: int = 50,
    ) -> None:
        row = next_rows[section]
        used_width = row_widths[section]
        if used_width and used_width + width > 12:
            row += 1
            used_width = 0
        form["datasource"] = f'{datasets[dataset_name].id}__table'
        form["viz_type"] = viz_type
        specs.append(
            {
                "section": section,
                "name": name,
                "dataset": dataset_name,
                "viz_type": viz_type,
                "form": form,
                "row": row,
                "width": width,
                "height": height,
                "description": description,
            }
        )
        used_width += width
        if used_width >= 12:
            next_rows[section] = row + 1
            row_widths[section] = 0
        else:
            next_rows[section] = row
            row_widths[section] = used_width

    def add_big_number(
        section: str,
        name: str,
        dataset_name: str,
        field: str,
        aggregate: str,
        label: str,
        width: int = 3,
        filters: list[dict] | None = None,
        number_format: str = "SMART_NUMBER",
        description: str = "",
    ) -> None:
        form = {
            "metric": metric(dataset_name, field, aggregate, label),
            "adhoc_filters": filters or [],
            "show_metric_name": False,
            "show_trend_line": False,
            "y_axis_format": number_format,
            "extra_form_data": {},
        }
        add_spec(
            section,
            name,
            dataset_name,
            "big_number_total",
            form,
            width,
            description or f"{label}; source: {dataset_name}.",
        )

    def add_bar(
        section: str,
        name: str,
        dataset_name: str,
        dimension: str,
        metrics: list[dict],
        width: int = 6,
        filters: list[dict] | None = None,
        horizontal: bool = True,
        description: str = "",
        row_limit: int = 50,
    ) -> None:
        form = {
            "x_axis": dimension,
            "xAxisForceCategorical": True,
            "metrics": metrics,
            "groupby": [],
            "adhoc_filters": filters or [],
            "row_limit": row_limit,
            "order_desc": True,
            "orientation": "horizontal" if horizontal else "vertical",
            "color_scheme": "supersetColors",
            "show_legend": len(metrics) > 1,
            "extra_form_data": {},
            "time_range": "No filter",
        }
        add_spec(section, name, dataset_name, "echarts_timeseries_bar", form, width, description)

    def add_line(
        section: str,
        name: str,
        dataset_name: str,
        time_column: str,
        metrics: list[dict],
        width: int = 6,
        filters: list[dict] | None = None,
        groupby: list[str] | None = None,
        grain: str = "P1D",
        description: str = "",
        time_range: str = "Last 30 days",
        viz_type: str = "echarts_timeseries_line",
    ) -> None:
        form = {
            "x_axis": time_column,
            "xAxisForceCategorical": False,
            "time_grain_sqla": grain,
            "metrics": metrics,
            "groupby": groupby or [],
            "adhoc_filters": filters or [],
            "row_limit": 1000,
            "order_desc": False,
            "color_scheme": "supersetColors",
            "show_legend": bool(groupby) or len(metrics) > 1,
            "rich_tooltip": True,
            "extra_form_data": {},
            "time_range": time_range,
        }
        add_spec(section, name, dataset_name, viz_type, form, width, description)

    def add_pie(
        section: str,
        name: str,
        dataset_name: str,
        dimension: str,
        metric_spec: dict,
        width: int = 6,
        description: str = "",
    ) -> None:
        form = {
            "groupby": [dimension],
            "metric": metric_spec,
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
        add_spec(section, name, dataset_name, "pie", form, width, description)

    def add_table(
        section: str,
        name: str,
        dataset_name: str,
        fields: list[str],
        width: int = 12,
        filters: list[dict] | None = None,
        description: str = "",
        row_limit: int = 20,
    ) -> None:
        form = {
            "all_columns": fields,
            "groupby": [],
            "metrics": [],
            "adhoc_filters": filters or [],
            "query_mode": "raw",
            "row_limit": row_limit,
            "server_page_length": min(row_limit, 10),
            "server_pagination": True,
            "include_search": True,
            "allow_render_html": False,
            "allow_rearrange_columns": True,
            "order_by_cols": [],
            "extra_form_data": {},
        }
        add_spec(section, name, dataset_name, "table", form, width, description)

    def add_heatmap(
        section: str,
        name: str,
        dataset_name: str,
        x_axis: str,
        y_axis: str,
        metric_spec: dict,
        description: str,
    ) -> None:
        form = {
            "x_axis": x_axis,
            "y_axis": y_axis,
            "metric": metric_spec,
            "adhoc_filters": [],
            "row_limit": 3000,
            "linear_color_scheme": "blue_white_yellow",
            "normalize_across": "heatmap",
            "show_legend": True,
            "extra_form_data": {},
        }
        add_spec(section, name, dataset_name, "heatmap_v2", form, 12, description)

    def add_bubble(
        section: str,
        name: str,
        dataset_name: str,
        x_field: str,
        y_field: str,
        size_field: str,
        entity_field: str,
        series_field: str,
        description: str,
    ) -> None:
        form = {
            "series": series_field,
            "entity": entity_field,
            "x": metric(dataset_name, x_field, "AVG", x_field),
            "y": metric(dataset_name, y_field, "AVG", y_field),
            "size": metric(dataset_name, size_field, "AVG", size_field),
            "row_limit": 100,
            "max_bubble_size": "25",
            "opacity": 0.72,
            "color_scheme": "supersetColors",
            "extra_form_data": {},
        }
        add_spec(section, name, dataset_name, "bubble_v2", form, 6, description)

    def add_waterfall(
        section: str,
        name: str,
        dataset_name: str,
        dimension: str,
        metric_spec: dict,
        filters: list[dict],
        description: str,
    ) -> None:
        form = {
            "x_axis": dimension,
            "metric": metric_spec,
            "groupby": [],
            "adhoc_filters": filters,
            "row_limit": 20,
            "show_legend": False,
            "show_total": True,
            "show_value": True,
            "total_label": "Net opportunity",
            "increase_label": "Value added",
            "decrease_label": "Value at risk / cost",
            "increase_color": {"r": 22, "g": 163, "b": 106, "a": 1},
            "decrease_color": {"r": 220, "g": 76, "b": 76, "a": 1},
            "total_color": {"r": 20, "g": 43, "b": 61, "a": 1},
            "y_axis_format": "SMART_NUMBER",
            "extra_form_data": {},
        }
        add_spec(section, name, dataset_name, "waterfall", form, 6, description)

    # 01 — decision KPIs and fleet direction.
    if iot_kpis is not None:
        add_big_number("executive", "Active containers", "DASHBOARD_EXECUTIVE_KPIS", "ACTIVE_CONTAINERS", "MAX", "Active containers")
        add_big_number("executive", "Healthy container rate", "DASHBOARD_EXECUTIVE_KPIS", "HEALTHY_CONTAINER_PCT", "MAX", "Healthy containers (%)", number_format=".1f")
        add_big_number(
            "executive",
            "High-risk containers",
            "DASHBOARD_EXECUTIVE_KPIS",
            "HIGH_RISK_CONTAINERS",
            "MAX",
            "High-risk containers",
            description="In-transit containers with a last recorded risk score of at least 35. Check the freshness panel because stale readings remain included.",
        )
        add_big_number("executive", "Open alerts", "DASHBOARD_EXECUTIVE_KPIS", "OPEN_ALERTS", "MAX", "Open alerts")
        add_pie(
            "executive",
            "Fleet health mix",
            "MART_LIVE_MONITORING",
            "health_status",
            metric("MART_LIVE_MONITORING", "container_id", "COUNT_DISTINCT", "Containers"),
            description="Latest container status mix. Stale and unmonitored containers remain distinct categories.",
        )
        if "MART_CONTAINER_HEALTH" in iot_datasets:
            add_line(
                "executive",
                "Daily fleet risk score",
                "MART_CONTAINER_HEALTH",
                "event_time",
                [metric("MART_CONTAINER_HEALTH", "risk_score", "AVG", "Average risk score")],
                description="Daily average configured-threshold risk score from persisted container readings. One bar represents each observed date; the current sample contains a single event date.",
                viz_type="echarts_timeseries_bar",
            )
        currencies = []
        if "MART_FINANCIAL_ARBITRAGE_LATEST" in iot_datasets:
            with iot_db.get_sqla_engine(schema="public", nullpool=True) as engine:
                with engine.connect() as conn:
                    currencies = [
                        str(row[0])
                        for row in conn.execute(
                            text(
                                'SELECT DISTINCT currency FROM public."MART_FINANCIAL_ARBITRAGE_LATEST" '
                                "WHERE currency IS NOT NULL ORDER BY currency"
                            )
                        )
                    ]
            for currency in currencies:
                add_big_number(
                    "executive",
                    f"Estimated net opportunity · {currency}",
                    "MART_FINANCIAL_ARBITRAGE_LATEST",
                    "net_opportunity",
                    "SUM",
                    f"Estimated net opportunity ({currency})",
                    filters=equality_filter("currency", currency),
                    description=f"Estimated net opportunity in {currency}; currencies are never combined.",
                )
    else:
        add_big_number(
            "executive",
            "Shipments in source scope",
            "SHIPMENT_OVERVIEW",
            "UNIQUE_SHIPMENTS",
            "MAX",
            "Shipments in source scope",
            description="The current Snowflake shipment source reports an aggregate shipment count, not active container IDs.",
        )
        add_bar(
            "executive",
            "Shipment record quality",
            "DASHBOARD_SHIPMENT_QUALITY",
            "QUALITY_METRIC",
            [metric("DASHBOARD_SHIPMENT_QUALITY", "RECORD_COUNT", "MAX", "Records")],
            width=9,
            description="Categories come from the supplied summary and may overlap.",
        )
    if team_live_dataset is not None and iot_kpis is None:
        add_big_number(
            "executive",
            "Registered containers",
            "DASHBOARD_TEAM_LIVE_MONITORING",
            "container_id",
            "COUNT_DISTINCT",
            "Registered containers",
            description="Distinct containers in the team pipeline's latest-reading view; this source does not identify active transit status.",
        )
        add_big_number(
            "executive",
            "Containers with telemetry",
            "DASHBOARD_TEAM_LIVE_MONITORING",
            "container_id",
            "COUNT_DISTINCT",
            "Containers with telemetry",
            filters=equality_filter("operational_status", "sensor_data_available"),
            description="Containers whose latest-reading view contains a sensor event. This is telemetry coverage, not a health assessment.",
        )
        add_big_number(
            "executive",
            "Containers without readings",
            "DASHBOARD_TEAM_LIVE_MONITORING",
            "container_id",
            "COUNT_DISTINCT",
            "Containers without readings",
            filters=equality_filter("operational_status", "no_data"),
            description="Registered containers with no sensor event in the latest-reading view.",
        )

    # 02 — distinct sensor telemetry and historical ambient city context.
    if "MART_CONTAINER_HEALTH" in iot_datasets:
        for field, label, unit in [
            ("temperature_c", "Container temperature", "°C"),
            ("humidity_pct", "Container humidity", "%"),
            ("vibration_g", "Container vibration", "g"),
        ]:
            add_line(
                "climate",
                f"Daily {label.lower()}",
                "MART_CONTAINER_HEALTH",
                "event_time",
                [metric("MART_CONTAINER_HEALTH", field, "AVG", f"Average {label.lower()} ({unit})")],
                width=4,
                description=f"Daily average {label.lower()} in {unit}, based on persisted container readings. One bar represents each observed date; the current sample contains a single event date.",
                viz_type="echarts_timeseries_bar",
            )
    elif team_live_dataset is not None:
        for field, label, unit in [
            ("temperature_c", "Latest temperature", "°C"),
            ("humidity_pct", "Latest humidity", "%"),
            ("vibration_g", "Latest vibration", "g"),
        ]:
            add_bar(
                "climate",
                f"{label} by container",
                "DASHBOARD_TEAM_LIVE_MONITORING",
                "container_id",
                [metric("DASHBOARD_TEAM_LIVE_MONITORING", field, "AVG", f"{label} ({unit})")],
                width=4,
                description=f"Latest available {label.lower()} per container from the shared pipeline view. This view retains one reading per container, so it cannot show a historical trend.",
                row_limit=40,
            )
    if kaggle_weather is not None:
        add_bar(
            "climate",
            "Historical city temperature comparison",
            kaggle_weather_name,
            "CITY",
            [metric(kaggle_weather_name, "AVG_TEMP_C", "AVG", "Average temperature (°C)")],
            width=6,
            description="Daily city weather aggregated across the Kaggle source period. Ambient weather is not container telemetry.",
            row_limit=40,
        )
        if "DASHBOARD_KAGGLE_WEATHER_ANOMALY" in datasets:
            add_heatmap(
                "climate",
                "Historical city temperature anomaly",
                "DASHBOARD_KAGGLE_WEATHER_ANOMALY",
                "OBSERVATION_MONTH",
                "CITY",
                metric("DASHBOARD_KAGGLE_WEATHER_ANOMALY", "TEMP_ANOMALY_C", "AVG", "Temperature vs city baseline (°C)"),
                "Monthly average temperature deviation from each city's own source-period average. This is historical context, not a live cargo anomaly.",
            )
    else:
        add_bar(
            "climate",
            "Supplied city climate summary",
            "CITY_WEATHER_SUMMARY",
            "CITY",
            [metric("CITY_WEATHER_SUMMARY", "AVG_TEMPERATURE", "AVG", "Average temperature")],
            width=6,
            description="Pre-aggregated city weather summary. The source has no timestamps or container sensor readings.",
            row_limit=30,
        )
    add_bubble(
        "climate",
        "City temperature, rainfall and wind",
        "CITY_WEATHER_SUMMARY",
        "AVG_TEMPERATURE",
        "AVG_RAINFALL",
        "AVG_WIND_SPEED",
        "CITY",
        "COUNTRY",
        "Each point is a city. Temperature is compared with average rainfall, bubble size reflects wind speed, and color separates countries.",
    )
    add_heatmap(
        "climate",
        "Temperature range by country",
        "DASHBOARD_COUNTRY_TEMPERATURE",
        "TEMPERATURE_RANGE",
        "COUNTRY",
        metric("DASHBOARD_COUNTRY_TEMPERATURE", "AVERAGE_TEMPERATURE", "MAX", "Average temperature"),
        "Compares the supplied average minimum, average, and average maximum temperatures across country codes. This is an aggregate summary, not a time series.",
    )

    # 03 — thresholds, current risk, and a clear model limitation.
    if "MART_LIVE_MONITORING" in iot_datasets:
        add_pie(
            "health",
            "Spoilage risk distribution",
            "MART_LIVE_MONITORING",
            "health_status",
            metric("MART_LIVE_MONITORING", "container_id", "COUNT_DISTINCT", "Containers"),
            description="Configured-threshold health categories; these are not validated spoilage probabilities.",
        )
        add_bar(
            "health",
            "Risk score by product",
            "MART_RISK_INTELLIGENCE",
            "product",
            [metric("MART_RISK_INTELLIGENCE", "risk_score", "AVG", "Average risk score")],
            description="Average threshold-heuristic score by product, based on recorded sensor events.",
        )
        add_table(
            "health",
            "High-risk container details",
            "MART_LIVE_MONITORING",
            ["container_id", "product", "destination", "temperature_c", "humidity_pct", "risk_score", "health_status", "open_alert_count", "sensor_freshness_seconds", "last_reading_at"],
            width=12,
            filters=[
                {
                    "clause": "WHERE",
                    "subject": "risk_score",
                    "operator": ">=",
                    "comparator": 35,
                    "expressionType": "SIMPLE",
                    "filterOptionName": f"risk_{uuid.uuid4().hex[:12]}",
                }
            ],
            description="Containers whose last recorded score is at least 35. Freshness is separate, so stale high-risk readings remain visible. The model does not estimate remaining shelf life.",
            row_limit=25,
        )
        add_table(
            "health",
            "Sensor threshold deviations",
            "MART_RISK_INTELLIGENCE",
            ["event_time", "container_id", "product", "temperature_c", "min_temp_c", "max_temp_c", "temperature_deviation_c", "humidity_pct", "max_humidity_pct", "humidity_deviation_pct", "vibration_g", "max_vibration_g", "vibration_deviation_g", "risk_score", "risk_classification"],
            width=12,
            description="Recorded sensor values beside configured bounds and calculated deviations. No time-to-spoilage estimate is available.",
            row_limit=25,
        )
    else:
        add_table(
            "health",
            "Supplied risk summary",
            "DASHBOARD_SHIPMENT_RISK",
            ["RISK_BAND", "TOTAL_RECORDS", "PERCENTAGE", "FAIL_SAFE_COUNT", "GUARDRAIL_COUNT"],
            width=12,
            description="Pre-aggregated source risk codes. This source has no container-level detail or time-to-spoilage estimate.",
            row_limit=10,
        )
    if team_live_dataset is not None and "MART_LIVE_MONITORING" not in iot_datasets:
        add_pie(
            "health",
            "Latest telemetry availability",
            "DASHBOARD_TEAM_LIVE_MONITORING",
            "operational_status",
            metric(
                "DASHBOARD_TEAM_LIVE_MONITORING",
                "container_id",
                "COUNT_DISTINCT",
                "Containers",
            ),
            description="Counts containers with or without a latest sensor reading. The source does not expose thresholds or spoilage-risk fields.",
        )
        add_table(
            "health",
            "Latest container telemetry",
            "DASHBOARD_TEAM_LIVE_MONITORING",
            [
                "container_id",
                "product",
                "destination",
                "temperature_c",
                "humidity_pct",
                "vibration_g",
                "operational_status",
                "last_reading_at",
            ],
            width=12,
            description="Latest sensor values exposed by the shared pipeline view. Health thresholds, risk scores, and remaining shelf life are not present in this source.",
            row_limit=25,
        )

    # 04 — matched price opportunities and a separately labeled Kaggle retail benchmark.
    if "MART_FINANCIAL_ARBITRAGE_LATEST" in iot_datasets:
        for index, currency in enumerate(currencies):
            filters = equality_filter("currency", currency)
            row_start = next_rows["arbitrage"]
            add_bar(
                "arbitrage",
                f"Contract and destination prices · {currency}",
                "MART_FINANCIAL_ARBITRAGE_LATEST",
                "product",
                [
                    metric("MART_FINANCIAL_ARBITRAGE_LATEST", "contract_price_per_kg", "AVG", f"Contract ({currency}/kg)"),
                    metric("MART_FINANCIAL_ARBITRAGE_LATEST", "destination_price_per_kg", "AVG", f"Matched destination quote ({currency}/kg)"),
                ],
                width=6,
                filters=filters,
                horizontal=False,
                description=f"Matched contract and destination quotes per kilogram in {currency}; no alternate-route distance is modeled.",
            )
            if "MART_FINANCIAL_ARBITRAGE_BRIDGE" in iot_datasets:
                add_waterfall(
                    "arbitrage",
                    f"Estimated opportunity bridge · {currency}",
                    "MART_FINANCIAL_ARBITRAGE_BRIDGE",
                    "component",
                    metric("MART_FINANCIAL_ARBITRAGE_BRIDGE", "amount", "SUM", f"Impact ({currency})"),
                    equality_filter("currency", currency),
                    f"Gross price spread, estimated spoilage loss, and logistics cost in {currency}. The result is a model estimate, not a guaranteed return.",
                )
        if not currencies:
            add_bar(
                "arbitrage",
                "Shipment data completeness",
                "DASHBOARD_SHIPMENT_QUALITY",
                "QUALITY_METRIC",
                [metric("DASHBOARD_SHIPMENT_QUALITY", "RECORD_COUNT", "MAX", "Source records")],
                width=6,
                description="Coverage and quality counts from the supplied Snowflake shipment summary. These are not price quotes or financial opportunities.",
                row_limit=10,
            )
            add_bar(
                "arbitrage",
                "Shipment risk by source risk band",
                "DASHBOARD_SHIPMENT_RISK",
                "RISK_BAND",
                [metric("DASHBOARD_SHIPMENT_RISK", "TOTAL_RECORDS", "SUM", "Shipment records")],
                width=6,
                description="Aggregate shipment counts by the source risk band. This is shipment-level reference context, not container-level spoilage or arbitrage risk.",
                row_limit=10,
            )
        if currencies:
            add_table(
                "arbitrage",
                "Latest matched opportunities",
                "MART_FINANCIAL_ARBITRAGE_LATEST",
                ["container_id", "product", "origin", "destination", "currency", "quantity_kg", "contract_price_per_kg", "destination_price_per_kg", "gross_market_spread", "expected_spoilage_loss", "logistics_cost", "net_opportunity", "opportunity_status", "calculated_at"],
                width=12,
                description="Matched destination quotes from the current finance mart. No alternative route distance or reroute recommendation is supplied.",
                row_limit=25,
            )
    else:
        add_bar(
            "arbitrage",
            "Shipment source quality by category",
            "DASHBOARD_SHIPMENT_QUALITY",
            "QUALITY_METRIC",
            [metric("DASHBOARD_SHIPMENT_QUALITY", "RECORD_COUNT", "MAX", "Records")],
            width=12,
            description="The supplied Snowflake views do not contain commodity prices or financial opportunities.",
            row_limit=10,
        )
    if kaggle_avocado_name in snowflake_datasets:
        add_line(
            "arbitrage",
            "Historical avocado retail price · USD per avocado",
            kaggle_avocado_name,
            "OBSERVATION_DATE",
            [metric(kaggle_avocado_name, "AVG_PRICE_USD_PER_AVOCADO", "AVG", "Average retail price (USD / avocado)")],
            width=6,
            groupby=["PRODUCT_TYPE"],
            grain="P1W",
            time_range="No filter",
            description="Weekly US regional retail averages from 2015–2018, shown per avocado. Keep separate from container finance prices quoted per kilogram.",
        )
        add_bar(
            "arbitrage",
            "Historical avocado retail price by region",
            kaggle_avocado_name,
            "REGION",
            [metric(kaggle_avocado_name, "AVG_PRICE_USD_PER_AVOCADO", "AVG", "Average price (USD / avocado)")],
            width=6,
            description="Historical regional retail benchmark in USD per avocado; it excludes freight, handling, and shipment route feasibility.",
            row_limit=54,
        )

    # 05 — freshness, persisted readings, and alert workload.
    if "MART_LIVE_MONITORING" in iot_datasets:
        add_bar(
            "operations",
            "Sensor freshness by container",
            "MART_LIVE_MONITORING",
            "container_id",
            [metric("MART_LIVE_MONITORING", "sensor_freshness_seconds", "MAX", "Sensor age (seconds)")],
            width=6,
            description="Age of the latest stored reading for each container. A high value indicates stale telemetry.",
            row_limit=25,
        )
        add_bar(
            "operations",
            "Open alerts by container",
            "MART_LIVE_MONITORING",
            "container_id",
            [metric("MART_LIVE_MONITORING", "open_alert_count", "MAX", "Open alerts")],
            width=6,
            description="Current open alert counts from the latest-container mart.",
            row_limit=25,
        )
        add_table(
            "operations",
            "Latest sensor updates",
            "MART_LIVE_MONITORING",
            ["container_id", "product", "origin", "destination", "temperature_c", "humidity_pct", "vibration_g", "health_status", "sensor_freshness_seconds", "open_alert_count", "last_reading_at"],
            width=12,
            description="Latest stored sensor reading and freshness per container. Readings are not a Kafka processing-lag history.",
            row_limit=25,
        )
        if "MART_CONTAINER_HEALTH" in iot_datasets:
            add_line(
                "operations",
                "Persisted sensor events per day",
                "MART_CONTAINER_HEALTH",
                "event_time",
                [metric("MART_CONTAINER_HEALTH", "event_id", "COUNT_DISTINCT", "Persisted readings")],
                width=12,
                filters=time_filter("event_time", "Last 30 days"),
                description="Count of persisted sensor events by observed date. The current sample contains one event date; this is not a Kafka consumer-lag measurement.",
                viz_type="echarts_timeseries_bar",
            )
    elif team_live_dataset is not None:
        add_bar(
            "operations",
            "Latest sensor age by container",
            "DASHBOARD_TEAM_LIVE_MONITORING",
            "container_id",
            [
                metric(
                    "DASHBOARD_TEAM_LIVE_MONITORING",
                    "sensor_age_seconds",
                    "MAX",
                    "Age of latest reading (seconds)",
                )
            ],
            width=6,
            description="Elapsed time since the latest stored reading, calculated at query time. The source contains no Kafka lag or ingestion-history fields.",
            row_limit=40,
        )
        add_table(
            "operations",
            "Latest sensor updates",
            "DASHBOARD_TEAM_LIVE_MONITORING",
            [
                "container_id",
                "product",
                "origin",
                "destination",
                "temperature_c",
                "humidity_pct",
                "vibration_g",
                "operational_status",
                "last_reading_at",
                "sensor_age_seconds",
            ],
            width=12,
            description="One latest-reading record per registered container. This view does not contain event delivery state, dead-letter counts, or processing lag.",
            row_limit=25,
        )

    # Use one stable dashboard record and preserve the existing local URL.
    dashboard_title = "AtmoSync | Climate & Supply Chain Command Center"
    dashboard_slug = "shipment-climate-overview"
    dashboard_description = (
        "One five-section AtmoSync dashboard for fleet health, container climate, "
        "threshold risk, matched financial opportunities, historical Kaggle "
        "context, and sensor freshness. Historical ambient weather and retail "
        "prices are distinct from live container telemetry and shipment finance. "
        "Time-to-spoilage, alternate-route recommendations, and historical Kafka "
        "lag are not available in the source marts."
    )
    dashboard = (
        db.session.query(Dashboard).filter_by(slug=dashboard_slug).one_or_none()
        or db.session.query(Dashboard)
        .filter_by(dashboard_title="Shipment & Climate Overview")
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
    tabs_id = f"TABS-{uuid.uuid4().hex[:16]}"
    position["GRID_ID"]["children"].append(tabs_id)
    position[tabs_id] = {
        "children": [],
        "id": tabs_id,
        "meta": {"defaultText": "Sections", "placeholder": "Choose a section"},
        "parents": ["ROOT_ID", "GRID_ID"],
        "type": "TABS",
    }
    for section in sections:
        section_key = section["key"]
        section_charts = [spec for spec in specs if spec["section"] == section_key]
        intro = section["intro"]
        note = section["missing"] if not section_charts else ""
        if section_key == "health":
            intro += " Time-to-spoilage is not estimated because no validated shelf-life model is available."
        if section_key == "arbitrage":
            intro += " No alternate-route recommendation or distance model is available."
        if section_key == "operations":
            intro += " Kafka lag and pipeline status are not stored as historical dashboard data."
        if team_live_dataset is not None:
            if section_key == "executive":
                intro += " The shared pipeline view supports registered-container and telemetry-coverage counts, but it does not identify active transit, health, or financial opportunity."
            if section_key == "climate":
                intro += " The shared pipeline view keeps only the latest reading per container; its container charts are comparisons, not historical trends."
            if section_key == "health":
                intro += " The shared view reports whether sensor data exists; it does not expose container thresholds, risk scores, or a spoilage ETA."
            if section_key == "arbitrage":
                intro += " The shared view does not expose market quotes, route costs, or calculated container opportunities."
            if section_key == "operations":
                intro += " Reading age is calculated at query time from the latest timestamp; event delivery and dead-letter records are not exposed in this view."
        if section_key == "climate" and kaggle_weather is None:
            intro += " The Kaggle daily city history is not yet loaded; the current city chart uses the supplied aggregate summary."
        if section_key == "arbitrage":
            has_currency_charts = any(
                spec["section"] == "arbitrage" and "Contract and destination prices" in spec["name"]
                for spec in specs
            )
            if not has_currency_charts:
                intro += " No priced container opportunities are currently returned by the marts; currency-specific charts will appear when those records are available."
            if kaggle_avocado_name not in snowflake_datasets:
                intro += " The Kaggle avocado history is not yet loaded."
        markdown = f"## {section['title']}\n\n{intro}"
        if note:
            markdown += f"\n\n_{note}_"

        tab_id = f"TAB-{uuid.uuid4().hex[:16]}"
        position[tabs_id]["children"].append(tab_id)
        position[tab_id] = {
            "children": [],
            "id": tab_id,
            "meta": {"text": section["title"]},
            "parents": ["ROOT_ID", "GRID_ID", tabs_id],
            "type": "TAB",
        }
        tab_parents = ["ROOT_ID", "GRID_ID", tabs_id, tab_id]

        section_row_id = f"ROW-{uuid.uuid4().hex[:16]}"
        section_node_id = f"MARKDOWN-{uuid.uuid4().hex[:16]}"
        position[tab_id]["children"].append(section_row_id)
        position[section_row_id] = {
            "children": [section_node_id],
            "id": section_row_id,
            "meta": {"background": "BACKGROUND_TRANSPARENT"},
            "parents": tab_parents,
            "type": "ROW",
        }
        position[section_node_id] = {
            "children": [],
            "id": section_node_id,
            "meta": {"code": markdown, "width": 12},
            "parents": [*tab_parents, section_row_id],
            "type": "MARKDOWN",
        }

        chart_rows: dict[int, list[dict]] = {}
        for spec in section_charts:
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

            node_id = f"CHART-{uuid.uuid4().hex[:16]}"
            chart_rows.setdefault(spec["row"], []).append(
                {"id": node_id, "chart": chart, "width": spec["width"], "height": spec["height"]}
            )
            chart_ids.append(chart.id)
            charts_for_dashboard.append(chart)
            chart_configuration[str(chart.id)] = {
                "id": chart.id,
                "crossFilters": {"scope": "global", "chartsInScope": []},
            }

        for row_number in sorted(chart_rows):
            row_id = f"ROW-{uuid.uuid4().hex[:16]}"
            position[tab_id]["children"].append(row_id)
            child_ids = []
            for item in chart_rows[row_number]:
                chart = item["chart"]
                child_ids.append(item["id"])
                position[item["id"]] = {
                    "children": [],
                    "id": item["id"],
                    "meta": {
                        "chartId": chart.id,
                        "height": item["height"],
                        "sliceName": chart.slice_name,
                        "uuid": str(chart.uuid),
                        "width": item["width"],
                    },
                    "parents": [*tab_parents, row_id],
                    "type": "CHART",
                }
            position[row_id] = {
                "children": child_ids,
                "id": row_id,
                "meta": {"background": "BACKGROUND_TRANSPARENT"},
                "parents": tab_parents,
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
    color_map = {
        "healthy": "#23866D",
        "warning": "#E4A340",
        "critical": "#C9564F",
        "stale": "#8796A5",
        "no_data": "#A8B3BD",
        "unscored": "#8796A5",
    }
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
            "label_colors": color_map,
            "shared_label_colors": list(color_map),
            "timed_refresh_immune_slices": [],
            "cross_filters_enabled": True,
            "default_filters": "{}",
            "refresh_frequency": 0,
        },
        separators=(",", ":"),
    )
    db.session.add(dashboard)

    # Remove only the five legacy AtmoSync dashboards from the old builder.
    legacy_slugs = {
        "atmosync-executive-overview",
        "atmosync-container-health-analytics",
        "atmosync-risk-intelligence",
        "atmosync-financial-arbitrage",
        "atmosync-live-container-monitoring",
    }
    for legacy in db.session.query(Dashboard).filter(Dashboard.slug.in_(legacy_slugs)).all():
        if legacy.id != dashboard.id:
            db.session.delete(legacy)

    db.session.commit()
    print(
        json.dumps(
            {
                "dashboard": dashboard.dashboard_title,
                "slug": dashboard.slug,
                "chart_count": len(charts_for_dashboard),
                "sections": [section["title"] for section in sections],
                "operational_marts_connected": bool(iot_datasets),
                "kaggle_weather_loaded": kaggle_weather_name in snowflake_datasets,
                "kaggle_avocado_loaded": kaggle_avocado_name in snowflake_datasets,
                "dashboard_url": f"/superset/dashboard/{dashboard.slug}/",
            },
            indent=2,
        )
    )
