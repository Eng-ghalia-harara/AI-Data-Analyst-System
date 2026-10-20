
"""Render charts from validated AI Data Analyst results."""

from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

# Tools whose results can be displayed as grouped bar charts.
CHART_SUPPORTED_TOOLS = {"group_aggregate", "top_n"}


def render_analysis_chart(
    message: dict[str, Any],
    message_index: int,
) -> None:
    """Display a labeled bar chart when the result contains grouped data."""

    # Read the tool and arguments selected by the agent.
    details = message.get("details") or {}
    tool_name = details.get("tool")
    arguments = details.get("arguments") or {}
    table = message.get("table")

    # Skip results that are not suitable for a grouped chart.
    if message.get("status") != "result":
        return
    # Skip charts for questions that ask for one specific answer.
    question = details.get("question", "")
    direct_answer_keywords = ["what is the cheapest", "most expensive product", "مين ارخص", " مين اغلى", "Which product is..."]
    if any(keyword in question.lower() for keyword in direct_answer_keywords):
        return

    
    if tool_name not in CHART_SUPPORTED_TOOLS:
        return

    if not isinstance(table, pd.DataFrame) or table.empty:
        return
    # Skip charts when there is only one result.
    if len(table) <= 1:
        return
    group_column = arguments.get("group_by")

    # The expected result contains the grouping column and aggregated value.
    if group_column not in table.columns or "value" not in table.columns:
        return

    chart_data = table[[group_column, "value"]].copy()

    # Keep only valid numeric values for the chart.
    chart_data["value"] = pd.to_numeric(
        chart_data["value"],
        errors="coerce",
    )
    chart_data = chart_data.dropna(subset=["value"])

    if chart_data.empty:
        return

    # Display missing category labels explicitly.
    chart_data[group_column] = (
        chart_data[group_column]
        .fillna("Missing")
        .astype(str)
    )

    # Limit the number of displayed categories for readability.
    total_groups = len(chart_data)
    chart_data = chart_data.head(25)

    operation = arguments.get("operation", "value")

    if tool_name == "group_aggregate":
        metric_column = arguments.get("column", "metric")
    else:
        metric_column = arguments.get("metric_column", "metric")

    operation_label = operation.title()
    y_label = f"{operation_label} of {metric_column}"
    chart_title = f"{y_label} by {group_column}"

    # Build the chart from the actual result returned by the analysis tool.
    fig = px.bar(
        chart_data,
        x=group_column,
        y="value",
        title=chart_title,
        labels={
            group_column: group_column,
            "value": y_label,
        },
        text_auto=True,
    )

    # Explicitly label the axes.
    fig.update_layout(
        xaxis_title=group_column,
        yaxis_title=y_label,
        showlegend=False,)

    st.plotly_chart(
        fig,use_container_width=True, key=f"analysis-chart-{message_index}",)

    if total_groups > len(chart_data):
        st.caption( f"Showing {len(chart_data)} of {total_groups} groups. ""The table above contains the available analysis results.")