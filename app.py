import json
import sqlite3

import altair as alt
import pandas as pd
import streamlit as st

from config import DB_PATH


def load_data() -> pd.DataFrame:
    conn = sqlite3.connect(DB_PATH)
    query = "SELECT * FROM responses ORDER BY id DESC"
    df = pd.read_sql_query(query, conn)
    conn.close()
    return df


def parse_json_list(value):
    if isinstance(value, list):
        return value
    if not value:
        return []
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


def parse_json_dict(value):
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        return {}


def clean_answer_text(text: str) -> str:
    return " ".join((text or "").strip().split())


def safe_pct(numerator: float, denominator: float) -> float:
    if denominator <= 0:
        return 0.0
    return 100.0 * float(numerator) / float(denominator)


def format_pct(value: float) -> str:
    return f"{float(value):.1f}%"


def format_pct_columns(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    formatted = df.copy()
    for col in columns:
        formatted[col] = pd.to_numeric(formatted[col], errors="coerce").fillna(0.0).map(format_pct)
    return formatted


def build_trend_chart(run_metrics: pd.DataFrame) -> alt.Chart:
    trend_long = run_metrics[
        [
            "run_dt",
            "answers",
            "client_visibility_rate",
            "client_citation_rate",
            "competitor_visibility_rate",
            "competitor_citation_rate",
            "share_of_voice",
            "citation_share",
        ]
    ].rename(
        columns={
            "client_visibility_rate": "Client visibility",
            "client_citation_rate": "Client citation",
            "competitor_visibility_rate": "Competitor visibility",
            "competitor_citation_rate": "Competitor citation",
            "share_of_voice": "Share of voice",
            "citation_share": "Citation share",
        }
    )
    trend_long = trend_long.melt(
        id_vars=["run_dt", "answers"], var_name="Metric", value_name="Rate (%)"
    )

    return (
        alt.Chart(trend_long)
        .mark_line(point=True)
        .encode(
            x=alt.X("run_dt:T", title="Run time (UTC)"),
            y=alt.Y("Rate (%):Q", title="Rate (%)", scale=alt.Scale(domain=[0, 100])),
            color=alt.Color("Metric:N", title="Series"),
            tooltip=[
                alt.Tooltip("run_dt:T", title="Run time"),
                alt.Tooltip("Metric:N"),
                alt.Tooltip("Rate (%):Q", format=".1f"),
                alt.Tooltip("answers:Q", title="Answers"),
            ],
        )
        .properties(height=340)
    )


def build_category_chart(category_metrics: pd.DataFrame) -> alt.Chart:
    chart_df = category_metrics[
        [
            "category",
            "answers",
            "Client visibility rate (%)",
            "Competitor visibility rate (%)",
        ]
    ].rename(
        columns={
            "category": "Category",
            "answers": "Answers",
            "Client visibility rate (%)": "Client visibility",
            "Competitor visibility rate (%)": "Competitor visibility",
        }
    )
    category_order = chart_df["Category"].tolist()
    chart_df = chart_df.melt(
        id_vars=["Category", "Answers"],
        var_name="Series",
        value_name="Rate (%)",
    )

    return (
        alt.Chart(chart_df)
        .mark_bar()
        .encode(
            x=alt.X("Category:N", title="Category", sort=category_order),
            xOffset="Series:N",
            y=alt.Y("Rate (%):Q", title="Visibility rate (%)", scale=alt.Scale(domain=[0, 100])),
            color=alt.Color("Series:N", title="Series"),
            tooltip=[
                alt.Tooltip("Category:N"),
                alt.Tooltip("Series:N"),
                alt.Tooltip("Rate (%):Q", format=".1f"),
                alt.Tooltip("Answers:Q"),
            ],
        )
        .properties(height=320)
    )


def summarize_entities(raw_value: str) -> str:
    entities = parse_json_dict(raw_value)
    client_terms = entities.get("client_terms_matched", [])
    competitor_matches = entities.get("competitor_term_matches", {})
    parts = []
    if client_terms:
        parts.append("Client terms: " + ", ".join(client_terms))
    if competitor_matches:
        competitor_summary = ", ".join(
            [f"{brand} ({', '.join(terms)})" for brand, terms in competitor_matches.items()]
        )
        parts.append("Competitor terms: " + competitor_summary)
    return " | ".join(parts) if parts else "No explicit brand terms matched."


def ensure_columns(df: pd.DataFrame) -> pd.DataFrame:
    defaults = {
        "model": "unknown",
        "urls": "[]",
        "competitor_cited_domains": "[]",
        "competitor_mentioned_brands": "[]",
        "normalized_cited_domains": "[]",
        "extracted_entities": "{}",
        "parser_output": "{}",
        "mention_reason": "",
        "citation_reason": "",
        "mention_confidence": 0.0,
        "citation_confidence": 0.0,
        "visibility_score": 0.0,
        "citation_score": 0.0,
        "share_of_voice_score": 0.0,
        "citation_share_score": 0.0,
    }
    for col, default in defaults.items():
        if col not in df.columns:
            df[col] = default
        else:
            df[col] = df[col].fillna(default)
    return df


def build_run_metrics(data: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for run_ts, run_df in data.groupby("run_ts", as_index=False):
        answers = len(run_df)
        client_mentions = int(run_df["client_mentioned"].sum())
        client_citations = int(run_df["client_cited"].sum())
        competitor_mentions = int(run_df["competitor_mentioned_count"].sum())
        competitor_citations = int(run_df["competitor_cited_count"].sum())
        rows.append(
            {
                "run_ts": run_ts,
                "run_dt": run_df["run_dt"].max(),
                "answers": answers,
                "client_visibility_rate": safe_pct(client_mentions, answers),
                "client_citation_rate": safe_pct(client_citations, answers),
                "competitor_visibility_rate": safe_pct(
                    (run_df["competitor_mentioned_count"] > 0).sum(), answers
                ),
                "competitor_citation_rate": safe_pct(
                    (run_df["competitor_cited_count"] > 0).sum(), answers
                ),
                "share_of_voice": safe_pct(client_mentions, client_mentions + competitor_mentions),
                "citation_share": safe_pct(client_citations, client_citations + competitor_citations),
            }
        )
    out = pd.DataFrame(rows)
    if not out.empty:
        out = out.sort_values("run_dt")
    return out


def main() -> None:
    st.set_page_config(page_title="AI Visibility Tracker", layout="wide")
    st.title("AI Visibility Tracker")
    st.caption(
        "Local-first tracking of AI visibility over time: client vs competitors, with transparent parser outputs."
    )

    try:
        df = load_data()
    except Exception as exc:
        st.error(f"Could not read {DB_PATH}. Run run_tracker.py first. Error: {exc}")
        return

    if df.empty:
        st.info("No data yet. Run: python run_tracker.py")
        return

    df = ensure_columns(df)
    for col in ["client_cited", "client_mentioned", "competitor_cited_count", "competitor_mentioned_count"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0).astype(int)
    for col in ["mention_confidence", "citation_confidence", "share_of_voice_score", "citation_share_score"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

    df["run_dt"] = pd.to_datetime(df["run_ts"], errors="coerce", utc=True)
    df = df.dropna(subset=["run_dt"]).copy()
    if df.empty:
        st.warning("No valid run timestamps found in data.")
        return

    with st.sidebar:
        st.header("Filters")
        categories = sorted(df["category"].dropna().unique().tolist())
        selected_categories = st.multiselect("Prompt categories", categories, default=categories)

        models = sorted(df["model"].dropna().unique().tolist())
        selected_models = st.multiselect("Models", models, default=models)

        min_date = df["run_dt"].min().date()
        max_date = df["run_dt"].max().date()
        selected_date_range = st.date_input(
            "Run date range",
            value=(min_date, max_date),
            min_value=min_date,
            max_value=max_date,
        )

    if isinstance(selected_date_range, tuple):
        start_date, end_date = selected_date_range
    else:
        start_date = selected_date_range
        end_date = selected_date_range

    mask = (
        df["category"].isin(selected_categories)
        & df["model"].isin(selected_models)
        & (df["run_dt"].dt.date >= start_date)
        & (df["run_dt"].dt.date <= end_date)
    )
    filtered = df[mask].copy()

    if filtered.empty:
        st.warning("No rows match current filters.")
        return

    total_answers = len(filtered)
    client_mentions = int(filtered["client_mentioned"].sum())
    client_citations = int(filtered["client_cited"].sum())
    competitor_mentions = int(filtered["competitor_mentioned_count"].sum())
    competitor_citations = int(filtered["competitor_cited_count"].sum())

    visibility_rate = safe_pct(client_mentions, total_answers)
    citation_rate = safe_pct(client_citations, total_answers)
    competitor_visibility_rate = safe_pct((filtered["competitor_mentioned_count"] > 0).sum(), total_answers)
    competitor_citation_rate = safe_pct((filtered["competitor_cited_count"] > 0).sum(), total_answers)
    share_of_voice = safe_pct(client_mentions, client_mentions + competitor_mentions)
    citation_share = safe_pct(client_citations, client_citations + competitor_citations)

    st.subheader("Top KPIs")
    c1, c2, c3 = st.columns(3)
    c4, c5, c6 = st.columns(3)
    c1.metric(
        "Visibility Rate",
        f"{visibility_rate:.1f}%",
        help="Percent of answers where the client is mentioned.",
    )
    c2.metric(
        "Citation Rate",
        f"{citation_rate:.1f}%",
        help="Percent of answers where the client domain appears in detected URLs/domains.",
    )
    c3.metric(
        "Competitor Visibility Rate",
        f"{competitor_visibility_rate:.1f}%",
        help="Percent of answers where at least one competitor is mentioned.",
    )
    c4.metric(
        "Competitor Citation Rate",
        f"{competitor_citation_rate:.1f}%",
        help="Percent of answers where at least one competitor domain is cited.",
    )
    c5.metric(
        "Share of Voice",
        f"{share_of_voice:.1f}%",
        help="Client mentions / (client mentions + competitor mentions).",
    )
    c6.metric(
        "Citation Share",
        f"{citation_share:.1f}%",
        help="Client citations / (client citations + competitor citations).",
    )
    st.caption(f"Filtered answers: {total_answers} | Runs: {filtered['run_ts'].nunique()}")

    st.subheader("Trend Over Time")
    run_metrics = build_run_metrics(filtered)
    if run_metrics.empty:
        st.info("Need at least one run for trend view.")
    else:
        st.caption("Client, competitor, and share metrics across each saved run.")
        st.altair_chart(build_trend_chart(run_metrics), use_container_width=True)
        with st.expander("Trend data table", expanded=False):
            trend_table = run_metrics.rename(
                columns={
                    "run_ts": "Run timestamp",
                    "answers": "Answers",
                    "client_visibility_rate": "Client visibility rate (%)",
                    "client_citation_rate": "Client citation rate (%)",
                    "competitor_visibility_rate": "Competitor visibility rate (%)",
                    "competitor_citation_rate": "Competitor citation rate (%)",
                    "share_of_voice": "Share of voice (%)",
                    "citation_share": "Citation share (%)",
                }
            )
            trend_table["Run timestamp"] = pd.to_datetime(
                trend_table["Run timestamp"], errors="coerce", utc=True
            ).dt.strftime("%Y-%m-%d %H:%M UTC")
            trend_table = format_pct_columns(
                trend_table,
                [
                    "Client visibility rate (%)",
                    "Client citation rate (%)",
                    "Competitor visibility rate (%)",
                    "Competitor citation rate (%)",
                    "Share of voice (%)",
                    "Citation share (%)",
                ],
            )
            st.dataframe(
                trend_table,
                use_container_width=True,
                hide_index=True,
            )

    st.subheader("Category Comparison")
    category_metrics = (
        filtered.groupby("category", as_index=False)
        .agg(
            answers=("id", "count"),
            client_mentions=("client_mentioned", "sum"),
            client_citations=("client_cited", "sum"),
            competitor_any_mentions=("competitor_mentioned_count", lambda s: int((s > 0).sum())),
            competitor_any_citations=("competitor_cited_count", lambda s: int((s > 0).sum())),
            competitor_mentions_total=("competitor_mentioned_count", "sum"),
            competitor_citations_total=("competitor_cited_count", "sum"),
        )
        .sort_values("answers", ascending=False)
    )
    category_metrics["Client visibility rate (%)"] = category_metrics.apply(
        lambda r: safe_pct(r["client_mentions"], r["answers"]), axis=1
    )
    category_metrics["Client citation rate (%)"] = category_metrics.apply(
        lambda r: safe_pct(r["client_citations"], r["answers"]), axis=1
    )
    category_metrics["Competitor visibility rate (%)"] = category_metrics.apply(
        lambda r: safe_pct(r["competitor_any_mentions"], r["answers"]), axis=1
    )
    category_metrics["Competitor citation rate (%)"] = category_metrics.apply(
        lambda r: safe_pct(r["competitor_any_citations"], r["answers"]), axis=1
    )
    category_metrics["Share of voice (%)"] = category_metrics.apply(
        lambda r: safe_pct(r["client_mentions"], r["client_mentions"] + r["competitor_mentions_total"]),
        axis=1,
    )
    category_metrics["Citation share (%)"] = category_metrics.apply(
        lambda r: safe_pct(r["client_citations"], r["client_citations"] + r["competitor_citations_total"]),
        axis=1,
    )
    st.caption("Grouped bars make the client vs competitor visibility rates easier to compare by category.")
    st.altair_chart(build_category_chart(category_metrics), use_container_width=True)
    category_table = format_pct_columns(
        category_metrics[
            [
                "category",
                "answers",
                "Client visibility rate (%)",
                "Client citation rate (%)",
                "Competitor visibility rate (%)",
                "Competitor citation rate (%)",
                "Share of voice (%)",
                "Citation share (%)",
            ]
        ].rename(
            columns={
                "category": "Category",
                "answers": "Answers",
            }
        ),
        [
            "Client visibility rate (%)",
            "Client citation rate (%)",
            "Competitor visibility rate (%)",
            "Competitor citation rate (%)",
            "Share of voice (%)",
            "Citation share (%)",
        ],
    )
    st.dataframe(
        category_table,
        use_container_width=True,
        hide_index=True,
    )

    st.subheader("Client vs Competitors")
    compare_df = pd.DataFrame(
        {
            "Group": ["Client", "Competitors"],
            "Visibility rate (%)": [visibility_rate, competitor_visibility_rate],
            "Citation rate (%)": [citation_rate, competitor_citation_rate],
        }
    ).set_index("Group")
    st.bar_chart(compare_df, use_container_width=True)
    st.caption("Rates represent the selected filters and date range.")

    st.subheader("Results Table")
    display = filtered.copy()
    display["run_label"] = display["run_dt"].dt.strftime("%Y-%m-%d %H:%M UTC")
    display["normalized_domains"] = display["normalized_cited_domains"].apply(
        lambda x: ", ".join(parse_json_list(x))
    )
    display["competitor_domains"] = display["competitor_cited_domains"].apply(
        lambda x: ", ".join(parse_json_list(x))
    )
    display["competitor_brands"] = display["competitor_mentioned_brands"].apply(
        lambda x: ", ".join(parse_json_list(x))
    )
    display["entities_summary"] = display["extracted_entities"].apply(summarize_entities)
    display["parser_reason"] = display.apply(
        lambda r: (r["mention_reason"] or "No mention reason.") + " " + (r["citation_reason"] or ""),
        axis=1,
    )
    display["parser_confidence"] = display.apply(
        lambda r: f"mention={float(r['mention_confidence']):.2f}, citation={float(r['citation_confidence']):.2f}",
        axis=1,
    )
    display["answer_preview"] = display["response_text"].fillna("").str.replace("\n", " ").str.slice(0, 180)

    st.dataframe(
        display[
            [
                "id",
                "run_label",
                "model",
                "prompt_id",
                "category",
                "client_mentioned",
                "client_cited",
                "competitor_mentioned_count",
                "competitor_cited_count",
                "normalized_domains",
                "entities_summary",
                "parser_reason",
                "parser_confidence",
                "answer_preview",
            ]
        ].rename(
            columns={
                "id": "Row ID",
                "run_label": "Run time",
                "model": "Model",
                "prompt_id": "Prompt ID",
                "category": "Category",
                "client_mentioned": "Client mentioned",
                "client_cited": "Client cited",
                "competitor_mentioned_count": "Competitors mentioned (#)",
                "competitor_cited_count": "Competitors cited (#)",
                "normalized_domains": "Normalized cited domains",
                "entities_summary": "Extracted entities",
                "parser_reason": "Parser decision reason",
                "parser_confidence": "Parser confidence",
                "answer_preview": "Answer preview",
            }
        ),
        use_container_width=True,
        hide_index=True,
    )

    st.subheader("Answer Drilldown")
    options = display[["id", "prompt_id", "category", "run_label"]].copy()
    options["label"] = options.apply(
        lambda r: f"Row {r['id']} | {r['run_label']} | {r['prompt_id']} | {r['category']}",
        axis=1,
    )
    selected_label = st.selectbox("Select answer", options["label"].tolist())
    selected_id = int(selected_label.split("|")[0].replace("Row", "").strip())
    row = display[display["id"] == selected_id].iloc[0]

    d1, d2, d3, d4 = st.columns(4)
    d1.metric("Client mentioned", "Yes" if int(row["client_mentioned"]) else "No")
    d2.metric("Client cited", "Yes" if int(row["client_cited"]) else "No")
    d3.metric("Competitors mentioned", int(row["competitor_mentioned_count"]))
    d4.metric("Competitors cited", int(row["competitor_cited_count"]))

    st.markdown("**Prompt**")
    st.write(row["prompt"])
    st.markdown("**Cleaned AI answer**")
    st.text_area("cleaned_answer", value=clean_answer_text(str(row["response_text"])), height=180, label_visibility="collapsed")

    st.markdown("**Extraction output**")
    col_a, col_b = st.columns(2)
    with col_a:
        st.write("Competitor domains mentioned/cited:", row["competitor_domains"] or "-")
        st.write("Competitor brands mentioned:", row["competitor_brands"] or "-")
        st.write("Normalized cited domains:", row["normalized_domains"] or "-")
    with col_b:
        st.write("Extracted URLs:", ", ".join(parse_json_list(row["urls"])) or "-")
        st.write("Parser mention reason:", row["mention_reason"] or "-")
        st.write("Parser citation reason:", row["citation_reason"] or "-")
        st.write(
            "Confidence:",
            f"mention={float(row['mention_confidence']):.2f}, citation={float(row['citation_confidence']):.2f}",
        )

    with st.expander("Raw parser JSON", expanded=False):
        st.json(parse_json_dict(row["parser_output"]))
    with st.expander("Raw response JSON", expanded=False):
        raw_json = str(row["response_json"]) if row["response_json"] is not None else "{}"
        try:
            st.json(json.loads(raw_json))
        except Exception:
            st.text_area("raw_response_json", value=raw_json, height=240, label_visibility="collapsed")


if __name__ == "__main__":
    main()
