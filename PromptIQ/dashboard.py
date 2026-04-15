"""PromptIQ Cost Dashboard - Local Streamlit visualization."""

import sqlite3
from datetime import datetime
from pathlib import Path
import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go

# Page config
st.set_page_config(
    page_title="PromptIQ Cost Dashboard",
    page_icon="📊",
    layout="wide",
)

# Database path (relative to this script's location)
DB_PATH = Path(__file__).parent / "promptiq_costs.db"


def load_requests(limit: int = 1000) -> pd.DataFrame:
    """Load session data from SQLite."""
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    try:
        query = """
            SELECT * FROM sessions
            ORDER BY timestamp DESC
            LIMIT ?
        """
        df = pd.read_sql_query(query, conn, params=(limit,))
    finally:
        conn.close()
    if not df.empty and "timestamp" in df.columns:
        df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df


def main():
    st.title("PromptIQ Cost Dashboard")
    st.markdown("Real-time visualization of LLM request costs and usage patterns")

    # Load data
    try:
        requests_df = load_requests()
    except Exception as e:
        st.error(f"Failed to load data: {e}")
        st.info(f"Make sure the database exists at: `{DB_PATH}`")
        st.stop()

    if requests_df.empty:
        st.warning("No data available yet. Make some API requests through PromptIQ to see cost data.")
        st.stop()

    # Schema is now automatically normalized in load_requests() via _normalize_schema()

    # Sidebar filters
    st.sidebar.header("Filters")

    # Date range filter
    min_date = requests_df["timestamp"].min().date()
    max_date = requests_df["timestamp"].max().date()
    date_range = st.sidebar.date_input(
        "Date Range",
        value=(min_date, max_date),
        min_value=min_date,
        max_value=max_date,
    )
    if len(date_range) == 2:
        start_date, end_date = date_range
        requests_df = requests_df[
            (requests_df["timestamp"].dt.date >= start_date)
            & (requests_df["timestamp"].dt.date <= end_date)
        ]

    # Classifier filter
    classifiers = ["All"] + sorted(requests_df["promptiq_classifier"].dropna().unique().tolist())
    selected_classifier = st.sidebar.selectbox("Classifier", classifiers)
    if selected_classifier != "All":
        requests_df = requests_df[requests_df["promptiq_classifier"] == selected_classifier]

    # Model filter
    models = ["All"] + sorted(requests_df["trend_ai_model"].dropna().unique().tolist())
    selected_model = st.sidebar.selectbox("Model", models)
    if selected_model != "All":
        requests_df = requests_df[requests_df["trend_ai_model"] == selected_model]

    # -------------------------------------------------------------------------
    # KPI Metrics Row
    # -------------------------------------------------------------------------
    st.header("Key Metrics")
    col1, col2, col3, col4, col5, col6, col7 = st.columns(7)

    total_cost = requests_df["total_cost_incurred"].sum()
    total_requests = len(requests_df)
    total_input_tokens = (requests_df["total_input_tokens"].sum())
    total_output_tokens = (requests_df["total_output_tokens"].sum())
    total_savings = requests_df["estimated_savings"].sum()
    avg_latency_ms = requests_df["time_taken_ms"].median()

    baseline_cost = total_cost + total_savings                                                                                                                                        
    savings_per_million_pct = (total_savings / baseline_cost * 100) if baseline_cost > 0 else 0.0 

    with col1:
        st.metric("Total Cost", f"${total_cost:.2f}")
    with col2:
        st.metric("Total Requests", f"{total_requests:,}")
    with col3:
        st.metric("Input Tokens", f"{total_input_tokens/1_000_000:,.3f} M")
    with col4:
        st.metric("Output Tokens", f"{total_output_tokens/1_000_000:,.3f} M")
    with col5:
        st.metric("Est. Savings", f"${total_savings:.2f}")
    with col6:
        st.metric("Savings %", f"{savings_per_million_pct:.2f}%")
    with col7:
        st.metric("Avg Latency", f"{avg_latency_ms/1000:,.2f} s")

    # -------------------------------------------------------------------------
    # Cost Analysis
    # -------------------------------------------------------------------------
    st.header("Cost Analysis")
    col1, col2, col3 = st.columns(3)

    with col1:
        # Cost by model (bar chart)
        model_costs = (
            requests_df.groupby("trend_ai_model")["total_cost_incurred"]
            .sum()
            .reset_index()
            .sort_values("total_cost_incurred", ascending=True)
        )
        if not model_costs.empty:
            fig_model = px.bar(
                model_costs,
                x="trend_ai_model",
                y="total_cost_incurred",
                title="Total Cost by Model",
                color="total_cost_incurred",
                color_continuous_scale="Blues",
                labels={"total_cost_incurred": "Cost ($)", "trend_ai_model": "Model"},
            )
            fig_model.update_layout(showlegend=False)
            st.plotly_chart(fig_model, use_container_width=True)

    with col2:
        # Classifier cost breakdown (pie chart)
        classifier_costs = (
            requests_df.groupby("promptiq_classifier")["total_cost_incurred"]
            .sum()
            .reset_index()
        )
        if not classifier_costs.empty:
            fig_cls = px.pie(
                classifier_costs,
                values="total_cost_incurred",
                names="promptiq_classifier",
                title="Cost Distribution by Classifier",
            )
            fig_cls.update_traces(textposition="inside", textinfo="percent+label")
            st.plotly_chart(fig_cls, use_container_width=True)

    with col3:
        # Calls routed to each model (pie chart)
        model_routing = (
            requests_df.groupby("trend_ai_model")
            .size()
            .reset_index(name="call_count")
        )
        if not model_routing.empty:
            fig_routing = px.pie(
                model_routing,
                values="call_count",
                names="trend_ai_model",
                title="% of Calls Routed to Each Model",
            )
            fig_routing.update_traces(textposition="inside", textinfo="percent+label")
            st.plotly_chart(fig_routing, use_container_width=True)

    # -------------------------------------------------------------------------
    # Cost per Million Tokens by Model
    # -------------------------------------------------------------------------
    st.header("Cost Efficiency")
    col1, col2, col3 = st.columns(3)

    with col1:
        model_efficiency = requests_df.groupby("trend_ai_model").agg(
            total_cost=("total_cost_incurred", "sum"),
            total_input=("total_input_tokens", "sum"),
            total_output=("total_output_tokens", "sum"),
            request_count=("id", "count"),
        ).reset_index()
        model_efficiency["total_tokens"] = (
            model_efficiency["total_input"].fillna(0)
            + model_efficiency["total_output"].fillna(0)
        )

        has_tokens = model_efficiency[model_efficiency["total_tokens"] > 0]
        note = ""

        if has_tokens.empty:
            # No token data at all — extrapolate using cost per request
            # scaled to a per-million-token basis using a 1000-token/request assumption
            ASSUMED_TOKENS_PER_REQUEST = 1000
            model_efficiency["total_tokens"] = (
                model_efficiency["request_count"] * ASSUMED_TOKENS_PER_REQUEST
            )
            note = " (extrapolated: no token data, assumed 1k tokens/request)"
        elif len(has_tokens) < len(model_efficiency):
            # Some models have token data — fill the rest from the average
            avg_tokens_per_request = (
                has_tokens["total_tokens"].sum() / has_tokens["request_count"].sum()
            )
            mask = model_efficiency["total_tokens"] == 0
            model_efficiency.loc[mask, "total_tokens"] = (
                model_efficiency.loc[mask, "request_count"] * avg_tokens_per_request
            )
            note = " (some models extrapolated)"

        model_efficiency["cost_per_million_tokens"] = (
            model_efficiency["total_cost"] / model_efficiency["total_tokens"]
        ) * 1_000_000

        fig_eff = px.bar(
            model_efficiency.sort_values("cost_per_million_tokens", ascending=False),
            x="trend_ai_model",
            y="cost_per_million_tokens",
            title="Cost per Million Tokens by Model" + note,
            color="cost_per_million_tokens",
            color_continuous_scale="Oranges",
            labels={
                "cost_per_million_tokens": "Cost / 1M Tokens ($)",
                "trend_ai_model": "Model",
            },
        )
        fig_eff.update_layout(showlegend=False)
        st.plotly_chart(fig_eff, use_container_width=True)

        with st.expander("Debug: Cost Efficiency Data"):
            st.dataframe(model_efficiency, use_container_width=True)

    with col2:
        # Average cost per request by model
        model_avg = (
            requests_df.groupby("trend_ai_model")["total_cost_incurred"]
            .mean()
            .reset_index()
            .rename(columns={"total_cost_incurred": "avg_cost"})
            .sort_values("avg_cost", ascending=True)
        )
        if not model_avg.empty:
            fig_avg = px.bar(
                model_avg,
                x="trend_ai_model",
                y="avg_cost",
                title="Average Cost per Request by Model",
                color="avg_cost",
                color_continuous_scale="Reds",
                labels={"avg_cost": "Avg Cost ($)", "trend_ai_model": "Model"},
            )
            fig_avg.update_layout(showlegend=False)
            st.plotly_chart(fig_avg, use_container_width=True)

    with col3:
        # Cost saved per model (estimated_savings)
        model_savings = (
            requests_df.groupby("trend_ai_model")["estimated_savings"]
            .sum()
            .reset_index()
            .rename(columns={"estimated_savings": "total_saved"})
            .sort_values("total_saved", ascending=True)
        )
        if not model_savings.empty and model_savings["total_saved"].sum() > 0:
            fig_savings = px.bar(
                model_savings,
                x="trend_ai_model",
                y="total_saved",
                title="Cost Saved by Model",
                color="total_saved",
                color_continuous_scale="Greens",
                labels={"total_saved": "Savings ($)", "trend_ai_model": "Model"},
            )
            fig_savings.update_layout(showlegend=False)
            st.plotly_chart(fig_savings, use_container_width=True)
        else:
            st.info("No savings data available yet.")

    # -------------------------------------------------------------------------
    # Classifier and Latency Analysis
    # -------------------------------------------------------------------------
    st.header("Classifier and Latency Analysis")
    col1, col2 = st.columns(2)

    with col1:
        # Classifier usage counts
        cls_counts = (
            requests_df.groupby("promptiq_classifier")
            .size()
            .reset_index(name="count")
        )
        if not cls_counts.empty:
            fig_cls_count = px.pie(
                cls_counts,
                values="count",
                names="promptiq_classifier",
                title="Classification Method Used",
            )
            fig_cls_count.update_traces(textposition="inside", textinfo="percent+label")
            st.plotly_chart(fig_cls_count, use_container_width=True)

    with col2:
        lat_by_model = (
            requests_df.groupby("trend_ai_model")["time_taken_ms"]
            .mean()
            .reset_index()
            .sort_values("time_taken_ms", ascending=True)
        )
        fig_lat_model = px.bar(
            lat_by_model,
            x="trend_ai_model",
            y="time_taken_ms",
            title="Average Latency by Model",
            color="time_taken_ms",
            color_continuous_scale="Reds",
            labels={"time_taken_ms": "Avg Latency (ms)", "trend_ai_model": "Model"},
        )
        fig_lat_model.update_layout(showlegend=False)
        st.plotly_chart(fig_lat_model, use_container_width=True)

    # -------------------------------------------------------------------------
    # Usage by User & Session
    # -------------------------------------------------------------------------
    st.header("Usage by User & Session")

    # Normalise nullable user_id
    user_df = requests_df.copy()
    user_df["user_label"] = user_df["user_id"].fillna("(anonymous)").apply(
        lambda x: x[:15] + "..." if len(x) > 15 else x
    )

    col1, col2 = st.columns(2)

    with col1:
        # Top users by request count
        top_users_req = (
            user_df.groupby("user_label")
            .size()
            .reset_index(name="requests")
            .sort_values("requests", ascending=True)
            .tail(15)
        )
        fig_user_req = px.bar(
            top_users_req,
            x="user_label",
            y="requests",
            title="Top Users by Request Count",
            color="requests",
            color_continuous_scale="Blues",
            labels={"requests": "Requests", "user_label": "User"},
        )
        fig_user_req.update_layout(showlegend=False)
        st.plotly_chart(fig_user_req, use_container_width=True)

    with col2:
        # Top users by total cost
        top_users_cost = (
            user_df.groupby("user_label")["total_cost_incurred"]
            .sum()
            .reset_index()
            .sort_values("total_cost_incurred", ascending=True)
            .tail(15)
        )
        fig_user_cost = px.bar(
            top_users_cost,
            x="user_label",
            y="total_cost_incurred",
            title="Top Users by Total Cost",
            color="total_cost_incurred",
            color_continuous_scale="Reds",
            labels={"total_cost_incurred": "Cost ($)", "user_label": "User"},
        )
        fig_user_cost.update_layout(showlegend=False)
        st.plotly_chart(fig_user_cost, use_container_width=True)

    col1, col2 = st.columns(2)

    with col1:
        # Token usage per user (input + output)
        token_per_user = (
            user_df.groupby("user_label")
            .agg(
                input_tokens=("total_input_tokens", "sum"),
                output_tokens=("total_output_tokens", "sum"),
            )
            .reset_index()
        )
        token_per_user["total_tokens"] = (
            token_per_user["input_tokens"] + token_per_user["output_tokens"]
        )
        token_per_user = token_per_user.sort_values("total_tokens", ascending=True).tail(15)
        fig_token_user = go.Figure()
        fig_token_user.add_trace(go.Bar(
            x=token_per_user["user_label"],
            y=token_per_user["input_tokens"],
            name="Input Tokens",
            marker_color="#9b59b6",
        ))
        fig_token_user.add_trace(go.Bar(
            x=token_per_user["user_label"],
            y=token_per_user["output_tokens"],
            name="Output Tokens",
            marker_color="#e67e22",
        ))
        fig_token_user.update_layout(
            barmode="stack",
            title="Token Usage per User",
            xaxis_title="User",
            yaxis_title="Tokens",
        )
        st.plotly_chart(fig_token_user, use_container_width=True)

    with col2:
        # Estimated savings per user
        savings_per_user = (
            user_df.groupby("user_label")["estimated_savings"]
            .sum()
            .reset_index(name="savings")
            .sort_values("savings", ascending=True)
            .tail(15)
        )
        fig_savings_user = px.bar(
            savings_per_user,
            x="user_label",
            y="savings",
            title="Estimated Savings per User",
            color="savings",
            color_continuous_scale="Greens",
            labels={"savings": "Savings ($)", "user_label": "User"},
        )
        fig_savings_user.update_layout(showlegend=False)
        st.plotly_chart(fig_savings_user, use_container_width=True)

    col1, col2 = st.columns(2)

    with col1:
        # Sessions per user
        sessions_per_user = (
            user_df.groupby("user_label")["session_id"]
            .nunique()
            .reset_index(name="sessions")
            .sort_values("sessions", ascending=True)
            .tail(15)
        )
        fig_sessions = px.bar(
            sessions_per_user,
            x="user_label",
            y="sessions",
            title="Sessions per User",
            color="sessions",
            color_continuous_scale="Purples",
            labels={"sessions": "Unique Sessions", "user_label": "User"},
        )
        fig_sessions.update_layout(showlegend=False)
        st.plotly_chart(fig_sessions, use_container_width=True)

    with col2:
        # Estimated savings per request (histogram)
        savings_df = requests_df.dropna(subset=["estimated_savings"])
        if not savings_df.empty:
            fig_savings_req = px.histogram(
                savings_df,
                x="estimated_savings",
                nbins=30,
                title="Estimated Savings per Request",
                color_discrete_sequence=["#27ae60"],
                labels={"estimated_savings": "Savings ($)"},
            )
            fig_savings_req.update_layout(bargap=0.05)
            st.plotly_chart(fig_savings_req, use_container_width=True)
        else:
            st.info("No estimated savings data available yet.")

    # Cost per session distribution (histogram)
    cost_per_session = (
        user_df.groupby("session_id")["total_cost_incurred"]
        .sum()
        .reset_index(name="session_cost")
    )
    fig_session_cost = px.histogram(
        cost_per_session,
        x="session_cost",
        nbins=30,
        title="Cost per Session Distribution",
        color_discrete_sequence=["#8e44ad"],
        labels={"session_cost": "Session Cost ($)"},
    )
    fig_session_cost.update_layout(bargap=0.05)
    st.plotly_chart(fig_session_cost, use_container_width=True)

    # Requests per session (top sessions table)
    st.subheader("Top Sessions by Cost")
    top_sessions = (
        user_df.groupby(["session_id", "user_label"])
        .agg(
            requests=("id", "count"),
            total_cost=("total_cost_incurred", "sum"),
            total_savings=("estimated_savings", "sum"),
            avg_latency_ms=("time_taken_ms", "mean"),
            models_used=("trend_ai_model", lambda x: ", ".join(sorted(x.dropna().unique()))),
        )
        .reset_index()
        .sort_values("total_cost", ascending=False)
        .head(20)
    )
    top_sessions["total_cost"] = top_sessions["total_cost"].apply(lambda x: f"${x:.6f}")
    top_sessions["total_savings"] = top_sessions["total_savings"].apply(
        lambda x: f"${x:.6f}" if pd.notna(x) else "—"
    )
    top_sessions["avg_latency_ms"] = top_sessions["avg_latency_ms"].apply(lambda x: f"{x:,.0f} ms")
    top_sessions.columns = [
        "Session ID", "User", "Requests", "Total Cost",
        "Total Savings", "Avg Latency", "Models Used",
    ]
    st.dataframe(top_sessions, use_container_width=True, hide_index=True)

    # -------------------------------------------------------------------------
    # Recent Requests Table
    # -------------------------------------------------------------------------
    st.header("Recent Requests")

    display_cols = [
        "timestamp",
        "trend_ai_model",
        "user_selected_model",
        "promptiq_classifier",
        "classifier_confidence",
        "cost_for_promptiq_classifier",
        "cost_for_trend_ai_model",
        "total_cost_incurred",
        "estimated_savings",
        "total_input_tokens",
        "total_output_tokens",
        "time_taken_ms",
    ]
    available_cols = [c for c in display_cols if c in requests_df.columns]
    display_df = requests_df[available_cols].head(50).copy()
    display_df["timestamp"] = display_df["timestamp"].dt.strftime("%Y-%m-%d %H:%M:%S")

    for money_col in ["cost_for_promptiq_classifier", "cost_for_trend_ai_model",
                       "total_cost_incurred", "estimated_savings"]:
        if money_col in display_df.columns:
            display_df[money_col] = display_df[money_col].apply(
                lambda x: f"${x:.6f}" if pd.notna(x) else "—"
            )

    if "classifier_confidence" in display_df.columns:
        display_df["classifier_confidence"] = display_df["classifier_confidence"].apply(
            lambda x: f"{x:.2%}" if pd.notna(x) else "—"
        )

    st.dataframe(display_df, use_container_width=True, hide_index=True)

    # -------------------------------------------------------------------------
    # Export
    # -------------------------------------------------------------------------
    st.sidebar.header("Export")
    if st.sidebar.button("Export to CSV"):
        csv = requests_df.to_csv(index=False)
        st.sidebar.download_button(
            label="Download CSV",
            data=csv,
            file_name=f"promptiq_costs_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            mime="text/csv",
        )

    # Footer
    st.markdown("---")
    st.markdown(
        f"**PromptIQ Cost Dashboard** | Data refreshes on page reload | "
        f"Last updated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    )


if __name__ == "__main__":
    main()
