"""Streamlit live operations, risk, and sensor quality dashboards."""

import pandas as pd
import psycopg
import snowflake.connector
import streamlit as st

from dashboard.data_quality import load_quality_metrics
from dashboard.live_data import (
    DashboardConfigurationError,
    assess_live_container,
    load_postgres_analytics,
    load_snowflake_analytics,
)


st.set_page_config(page_title="AtmoSync Live Analytics", layout="wide")
st.title("AtmoSync Live Analytics")
st.caption("Operational readings come from PostgreSQL; historical events come from Snowflake.")


@st.cache_data(ttl=30, show_spinner=False)
def cached_postgres_analytics():
    return load_postgres_analytics()


@st.cache_data(ttl=30, show_spinner=False)
def cached_snowflake_analytics():
    return load_snowflake_analytics()


def clear_live_data_cache():
    cached_postgres_analytics.clear()
    cached_snowflake_analytics.clear()


st.button("Refresh live data", on_click=clear_live_data_cache)

operations_tab, history_tab, quality_tab = st.tabs(
    ["Live Operations & Risk", "Snowflake Analytics", "Data Quality Report"]
)

with operations_tab:
    st.subheader("PostgreSQL operational view")
    try:
        postgres_data = cached_postgres_analytics()
    except (
        DashboardConfigurationError,
        OSError,
        ValueError,
        psycopg.Error,
    ) as error:
        st.error(
            "PostgreSQL live data is unavailable ({}). Verify dashboard "
            "database settings and PostgreSQL health.".format(type(error).__name__)
        )
    else:
        containers = postgres_data["containers"]
        outbox = postgres_data["outbox"]
        risks = [assess_live_container(row) for row in containers]
        risk_levels = [risk["risk_level"] for risk in risks]

        columns = st.columns(5)
        operational_kpis = (
            ("Registered Containers", len(containers)),
            ("Normal", risk_levels.count("NORMAL")),
            ("Elevated", risk_levels.count("ELEVATED")),
            ("High Risk", risk_levels.count("HIGH")),
            ("No Current Reading", risk_levels.count("NO_DATA")),
        )
        for column, (label, value) in zip(columns, operational_kpis):
            column.metric(label, value)

        outbox_columns = st.columns(3)
        for column, (label, key) in zip(
            outbox_columns,
            (
                ("Outbox Delivered", "delivered"),
                ("Outbox Pending", "pending"),
                ("Outbox Failed", "failed"),
            ),
        ):
            column.metric(label, outbox[key])

        if containers:
            rows = []
            for container, risk in zip(containers, risks):
                rows.append(
                    {
                        "Container": container["container_id"],
                        "Product": container["product"],
                        "Latest Reading": container["event_time"],
                        "Temperature °C": container["temperature_c"],
                        "Humidity %": container["humidity_pct"],
                        "Vibration g": container["vibration_g"],
                        "Risk": risk["risk_level"],
                        "Out-of-limit factors": risk["deviation_count"],
                        "Reason": "; ".join(risk["reasons"]),
                    }
                )
            st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
            st.caption(
                "Risk levels count registered operating-limit deviations; "
                "they are not spoilage probabilities or validated food-safety advice."
            )
        else:
            st.info("No registered containers are available in PostgreSQL.")

with history_tab:
    st.subheader("Snowflake historical sensor events")
    try:
        snowflake_data = cached_snowflake_analytics()
    except (
        DashboardConfigurationError,
        OSError,
        ValueError,
        snowflake.connector.Error,
    ) as error:
        st.error(
            "Snowflake analytics are unavailable ({}). Verify unattended "
            "authentication and read access to SENSOR_READINGS.".format(
                type(error).__name__
            )
        )
    else:
        summary = snowflake_data["summary"]
        columns = st.columns(3)
        for column, (label, key) in zip(
            columns,
            (
                ("Historical Readings", "total_readings"),
                ("Rows with Event ID", "event_id_readings"),
                ("Distinct Event IDs", "distinct_event_ids"),
            ),
        ):
            column.metric(label, summary[key])

        trends = pd.DataFrame(snowflake_data["trends"])
        if not trends.empty:
            trends["hour"] = pd.to_datetime(trends["hour"])
            st.subheader("Hourly readings (last seven days)")
            st.line_chart(
                trends.set_index("hour")[["reading_count"]],
            )
            st.subheader("Hourly sensor averages")
            st.line_chart(
                trends.set_index("hour")[
                    ["avg_temperature", "avg_humidity"]
                ],
            )
        else:
            st.info("No Snowflake readings were recorded in the last seven days.")

        recent = pd.DataFrame(snowflake_data["recent"])
        if not recent.empty:
            st.subheader("Latest Snowflake records")
            st.dataframe(recent, hide_index=True, use_container_width=True)

with quality_tab:
    st.subheader("Exported sensor data-quality report")
    try:
        metrics = load_quality_metrics()
    except (OSError, ValueError) as error:
        st.error("Unable to load the sensor data quality report: {}".format(error))
    else:
        if metrics is None:
            st.info(
                "No report is available. Generate one with "
                "`python -m pipeline.generate_quality_report`."
            )
        else:
            columns = st.columns(5)
            kpis = (
                ("Total Readings", metrics["total_readings"]),
                ("Valid Readings", metrics["valid_readings"]),
                ("Invalid Readings", metrics["invalid_readings"]),
                ("Duplicate Readings", metrics["duplicate_readings"]),
                ("Validity", "{}%".format(metrics["validity_percentage"])),
            )
            for column, (label, value) in zip(columns, kpis):
                column.metric(label, value)

            comparison = pd.DataFrame(
                {"Readings": [metrics["valid_readings"], metrics["invalid_readings"]]},
                index=["Valid", "Invalid"],
            )
            st.bar_chart(comparison)
