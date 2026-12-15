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
    load_weather_sensor_context,
)
from pipeline.arbitrage import (
    evaluate_arbitrage_opportunities,
    synthetic_demo_market_inputs,
)
from pipeline.spoilage_predictor import summarize_spoilage_observations


st.set_page_config(page_title="AtmoSync Live Analytics", layout="wide")
st.title("AtmoSync Live Analytics")
st.caption("Operational readings come from PostgreSQL; historical events come from Snowflake.")


@st.cache_data(ttl=30, show_spinner=False)
def cached_postgres_analytics():
    return load_postgres_analytics()


@st.cache_data(ttl=30, show_spinner=False)
def cached_snowflake_analytics():
    return load_snowflake_analytics()


@st.cache_data(show_spinner=False)
def cached_weather_sensor_context():
    return load_weather_sensor_context()


def clear_live_data_cache():
    cached_postgres_analytics.clear()
    cached_snowflake_analytics.clear()
    cached_weather_sensor_context.clear()


st.button("Refresh live data", on_click=clear_live_data_cache)

operations_tab, history_tab, arbitrage_tab, context_tab, quality_tab = st.tabs(
    [
        "Live Operations & Risk",
        "Snowflake Analytics",
        "Market Opportunity Demo",
        "Weather & Sensor Context",
        "Data Quality Report",
    ]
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

        selected_containers = st.multiselect(
            "Filter containers",
            options=[row["container_id"] for row in containers],
            default=[row["container_id"] for row in containers],
        )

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

        visible_containers = [
            row for row in containers
            if row["container_id"] in selected_containers
        ]
        visible_risks = [
            risk
            for row, risk in zip(containers, risks)
            if row["container_id"] in selected_containers
        ]
        if visible_containers:
            rows = []
            for container, risk in zip(visible_containers, visible_risks):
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
            st.dataframe(
                pd.DataFrame(rows),
                hide_index=True,
                width="stretch",
            )
            st.caption(
                "Risk levels count registered operating-limit deviations; "
                "they are not spoilage probabilities or validated food-safety advice."
            )
        elif not containers:
            st.info("No registered containers are available in PostgreSQL.")
        else:
            st.info("No containers match the selected filter.")

        recent_readings = pd.DataFrame(postgres_data["recent_readings"])
        st.subheader("Sampled reading history")
        st.caption(
            "Latest up to 500 PostgreSQL observations per container from the "
            "past 24 hours. Counts describe sampled readings only; they do "
            "not establish continuous exposure duration or spoilage probability."
        )
        if recent_readings.empty:
            st.info("No sensor observations are available in the 24-hour window.")
        else:
            history_rows = []
            selected_history = recent_readings.loc[
                recent_readings["container_id"].isin(selected_containers)
            ]
            for container_id, group in selected_history.groupby("container_id"):
                first = group.iloc[0]
                limits = {
                    "min_temp_c": first["min_temp_c"],
                    "max_temp_c": first["max_temp_c"],
                    "max_humidity_pct": first["max_humidity_pct"],
                    "max_vibration_g": first["max_vibration_g"],
                }
                summary = summarize_spoilage_observations(
                    group[
                        ["container_id", "timestamp", "temperature", "humidity", "vibration"]
                    ].to_dict("records"),
                    limits,
                )
                history_rows.append(
                    {
                        "Container": container_id,
                        "Valid observations": summary["valid_observations"],
                        "Invalid observations": summary["invalid_observations"],
                        "Observations with excursions": summary[
                            "observations_with_excursions"
                        ],
                        "Excursion observations (%)": summary[
                            "excursion_observation_percentage"
                        ],
                        "Temperature excursions": summary[
                            "excursions_by_sensor"
                        ]["temperature"],
                        "Humidity excursions": summary["excursions_by_sensor"][
                            "humidity"
                        ],
                        "Vibration excursions": summary[
                            "excursions_by_sensor"
                        ]["vibration"],
                    }
                )
            if history_rows:
                st.dataframe(
                    pd.DataFrame(history_rows),
                    hide_index=True,
                    width="stretch",
                )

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
            st.subheader("Hourly readings (UTC, last seven days)")
            hourly = trends.set_index("hour")
            if len(hourly) == 1:
                st.info(
                    "All {} matching readings fall within one UTC hour. "
                    "Showing bars because a single point cannot form a visible "
                    "line.".format(int(hourly["reading_count"].iloc[0]))
                )
                st.bar_chart(hourly[["reading_count"]])
                st.subheader("Hourly sensor averages (UTC)")
                temperature_column, humidity_column = st.columns(2)
                temperature_column.bar_chart(hourly[["avg_temperature"]])
                humidity_column.bar_chart(hourly[["avg_humidity"]])
                temperature_column.caption("Average temperature (°C)")
                humidity_column.caption("Average humidity (%)")
            else:
                st.line_chart(hourly[["reading_count"]])
                st.subheader("Hourly sensor averages (UTC)")
                st.line_chart(
                    hourly[["avg_temperature", "avg_humidity"]],
                )
        else:
            st.info(
                "No readings have a UTC measurement timestamp in the last "
                "seven days. The historical total above can include older "
                "records outside this chart window."
            )

        recent = pd.DataFrame(snowflake_data["recent"])
        if not recent.empty:
            container_options = sorted(
                recent["container_id"].dropna().unique().tolist()
            )
            selected_containers = st.multiselect(
                "Filter recent records by container",
                options=container_options,
                default=container_options,
            )
            recent = recent.loc[
                recent["container_id"].isin(selected_containers)
            ]
            st.subheader("Latest Snowflake records")
            if recent.empty:
                st.info("No recent records match the selected containers.")
            else:
                st.dataframe(recent, hide_index=True, width="stretch")

with arbitrage_tab:
    st.subheader("Price spread and route-cost calculator")
    st.warning(
        "SYNTHETIC DEMONSTRATION ONLY — all quotes, routes, costs, and "
        "DEMO-CREDITS values below are fictional. No live market feed exists "
        "in this project; do not use these results for purchasing decisions."
    )
    minimum_margin = st.number_input(
        "Minimum net margin (DEMO-CREDITS per DEMO-UNIT)",
        min_value=0.0,
        value=0.0,
        step=0.05,
        key="arbitrage_min_margin",
    )
    minimum_return = st.number_input(
        "Minimum estimated return (%)",
        min_value=0.0,
        value=0.0,
        step=0.5,
        key="arbitrage_min_return",
    )
    maximum_age = st.slider(
        "Maximum quote age (hours)",
        min_value=1.0,
        max_value=72.0,
        value=24.0,
        step=1.0,
    )
    demo_columns = st.columns(6)
    sample_prices = [
        demo_columns[0].number_input(
            "Product A buy price (demo credits)",
            min_value=0.01,
            value=2.50,
            step=0.05,
        ),
        demo_columns[1].number_input(
            "Product A sell price (demo credits)",
            min_value=0.01,
            value=2.85,
            step=0.05,
        ),
        demo_columns[2].number_input(
            "Product B buy price (demo credits)",
            min_value=0.01,
            value=4.10,
            step=0.05,
        ),
        demo_columns[3].number_input(
            "Product B sell price (demo credits)",
            min_value=0.01,
            value=4.75,
            step=0.05,
        ),
    ]
    sample_route_costs = [
        demo_columns[4].number_input(
            "Product A route cost (demo credits)",
            min_value=0.0,
            value=0.20,
            step=0.05,
        ),
        demo_columns[5].number_input(
            "Product B route cost (demo credits)",
            min_value=0.0,
            value=0.45,
            step=0.05,
        ),
    ]
    demo_quotes, demo_routes = synthetic_demo_market_inputs(
        prices=sample_prices,
        route_costs=sample_route_costs,
    )
    opportunities = evaluate_arbitrage_opportunities(
        demo_quotes,
        demo_routes,
        minimum_net_margin=minimum_margin,
        minimum_return_pct=minimum_return,
        maximum_quote_age_hours=maximum_age,
    )
    if opportunities:
        st.caption(
            "Ranked by estimated net margin per unit after the supplied "
            "synthetic route cost. This is a calculation demonstration, "
            "not a verified trade opportunity."
        )
        st.dataframe(
            pd.DataFrame(opportunities),
            hide_index=True,
            width="stretch",
        )
        chart_data = pd.DataFrame(opportunities).set_index("rank")[
            ["estimated_net_margin_per_unit"]
        ]
        st.bar_chart(chart_data)
    else:
        st.info("No synthetic examples meet the selected thresholds.")

with context_tab:
    st.subheader("Separate historical weather and simulated sensor context")
    try:
        context_data = cached_weather_sensor_context()
    except (OSError, ValueError, pd.errors.ParserError) as error:
        st.error(
            "Local context datasets could not be loaded ({}).".format(
                type(error).__name__
            )
        )
    else:
        weather = context_data["weather"]
        sensors = context_data["sensors"]
        alignment = context_data["alignment"]
        weather_start = weather["DATE"].min().date()
        weather_end = weather["DATE"].max().date()
        sensor_start = sensors["timestamp"].min()
        sensor_end = sensors["timestamp"].max()
        st.info(
            "No defensible row-level join is available: the weather file is "
            "city-keyed, the sensor snapshot has container IDs but no "
            "location mapping, and the datasets cover different dates. "
            "Nothing is imputed or joined."
        )
        st.write(
            "Weather date span:",
            str(weather_start),
            "to",
            str(weather_end),
            "| Sensor timestamp span (source timestamps):",
            str(sensor_start),
            "to",
            str(sensor_end),
        )
        st.caption(
            "{} sensor readings have no timezone and are excluded from "
            "weather alignment.".format(
                alignment["timezone_missing_sensor_timestamps"]
            )
        )
        st.metric(
            "UTC-date overlap of timezone-aware readings (not location-aligned)",
            alignment["preliminary_utc_calendar_date_overlap"],
        )

        weather_city = st.selectbox(
            "Historical weather city",
            options=sorted(weather["City"].dropna().unique().tolist()),
        )
        sensor_container = st.selectbox(
            "Simulated sensor container",
            options=sorted(sensors["container_id"].dropna().unique().tolist()),
        )
        weather_view = weather.loc[weather["City"] == weather_city].sort_values(
            "DATE"
        )
        sensor_view = sensors.loc[
            sensors["container_id"] == sensor_container
        ].sort_values("timestamp")
        sensor_view = sensor_view.assign(
            elapsed_seconds=(
                sensor_view["timestamp"] - sensor_view["timestamp"].min()
            ).dt.total_seconds()
        ).set_index("elapsed_seconds")
        weather_chart, sensor_chart = st.columns(2)
        with weather_chart:
            st.caption("Historical city weather — °C, dates shown in source timezone")
            st.line_chart(weather_view.set_index("DATE")[["TAVG", "TMIN", "TMAX"]])
        with sensor_chart:
            st.caption(
                "Simulated container readings — not live telemetry; "
                "x-axis is elapsed seconds from the first selected reading."
            )
            for variable, label in (
                ("temperature", "Temperature (°C)"),
                ("humidity", "Humidity (%)"),
                ("vibration", "Vibration (g)"),
            ):
                st.caption(label)
                st.line_chart(sensor_view[[variable]])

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
            if metrics.get("generated_at"):
                st.caption("Report generated: {}".format(metrics["generated_at"]))
            provenance = metrics.get("provenance")
            if provenance:
                source = provenance.get("source_file") or provenance.get("source")
                classification = provenance.get("data_classification")
                st.caption(
                    "Source: {}; classification: {}".format(
                        source or "unspecified",
                        classification or "unspecified",
                    )
                )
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
