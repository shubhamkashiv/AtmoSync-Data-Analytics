"""Streamlit dashboard for AtmoSync sensor data quality."""

import pandas as pd
import streamlit as st

from dashboard.data_quality import DEFAULT_QUALITY_REPORT, load_quality_metrics


st.set_page_config(page_title="AtmoSync Dashboard", layout="wide")
st.title("AtmoSync Dashboard")
st.header("Sensor Data Quality")

try:
    metrics = load_quality_metrics()
except (OSError, ValueError) as error:
    st.error("Unable to load the sensor data quality report: {}".format(error))
else:
    if metrics is None:
        st.info(
            "No sensor data quality report is available. Generate a report "
            "from real sensor readings and save it to `{}`.".format(
                DEFAULT_QUALITY_REPORT.relative_to(
                    DEFAULT_QUALITY_REPORT.parents[1]
                ).as_posix()
            )
        )
        st.markdown(
            "Use `check_data_quality(readings)` and "
            "`export_quality_report(summary, "
            '"reports/data_quality.json")`. See the README for an example.'
        )
    else:
        columns = st.columns(5)
        kpis = (
            ("Total Readings", metrics["total_readings"]),
            ("Valid Readings", metrics["valid_readings"]),
            ("Invalid Readings", metrics["invalid_readings"]),
            ("Duplicate Readings", metrics["duplicate_readings"]),
            (
                "Data Validity Percentage",
                "{}%".format(metrics["validity_percentage"]),
            ),
        )
        for column, (label, value) in zip(columns, kpis):
            column.metric(label, value)

        st.subheader("Valid vs. Invalid Readings")
        comparison = pd.DataFrame(
            {
                "Readings": [
                    metrics["valid_readings"],
                    metrics["invalid_readings"],
                ]
            },
            index=["Valid", "Invalid"],
        )
        st.bar_chart(comparison)
