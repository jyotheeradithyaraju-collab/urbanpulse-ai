import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import os
import io

# ==============================================================================
# SECTION 0 — PAGE CONFIG
# ==============================================================================
st.set_page_config(page_title="UrbanPulse AI", layout="wide")
st.title("🏙️ UrbanPulse AI — Bengaluru Office Location Advisor")
st.caption("⚠️ Figures are estimates based on sample data, not live or official measurements.")

# ==============================================================================
# SECTION 1 — SCENARIO MULTIPLIERS
# ==============================================================================
SCENARIOS = {
    "Base": {
        "rent_mult": 1.0,
        "congestion_mult": 1.0,
        "infra_mult": 1.0,
        "label": "Base",
    },
    "High growth": {
        "rent_mult": 1.20,
        "congestion_mult": 1.10,
        "infra_mult": 1.05,
        "label": "Predicted",
    },
    "Heavy congestion": {
        "rent_mult": 1.05,
        "congestion_mult": 1.35,
        "infra_mult": 1.08,
        "label": "Predicted",
    },
}

# Day-type multipliers applied to commute_min and congestion
DAY_TYPE_MULTIPLIERS = {
    "Weekday":     {"commute": 1.00, "congestion": 1.00},
    "Weekend":     {"commute": 0.65, "congestion": 0.60},
    "Monsoon day": {"commute": 1.30, "congestion": 1.25},
    "Event day":   {"commute": 1.45, "congestion": 1.40},
}

# Confidence label per area (based on insight quality)
AREA_CONFIDENCE = {
    "Whitefield": "Medium",
    "Electronic City": "Medium",
    "Hebbal/North Bengaluru": "High",
    "Outer Ring Road (Bellandur)": "Low",
    "Koramangala": "High",
    "Indiranagar": "Medium",
    "Manyata/Nagawara": "High",
    "Sarjapur Road": "Low",
}

# ==============================================================================
# SECTION 2 — DATA LOADING  (cached)
# ==============================================================================
@st.cache_data
def load_data():
    return pd.read_csv("data.csv")

raw_df = load_data()

# ==============================================================================
# SECTION 3 — SESSION STATE (defaults + demo/reset)
# ==============================================================================
DEFAULTS = {
    "team_size": 100,
    "current_area_idx": 0,
    "cost_per_min": 8,
    "w_cost": 40,
    "w_access": 35,
    "w_infra": 25,
}
DEMO_VALUES = {
    "team_size": 500,
    "current_area_idx": raw_df["area"].tolist().index("Whitefield") if "Whitefield" in raw_df["area"].tolist() else 0,
    "cost_per_min": 8,
    "w_cost": 40,
    "w_access": 35,
    "w_infra": 25,
}

# Initialise state from defaults on first run
for k, v in DEFAULTS.items():
    if k not in st.session_state:
        st.session_state[k] = v

demo_col, reset_col = st.columns([1, 1])
with demo_col:
    if st.button("🚀 Load demo: 500 employees in Whitefield"):
        for k, v in DEMO_VALUES.items():
            st.session_state[k] = v
        st.rerun()
with reset_col:
    if st.button("🔄 Reset to defaults"):
        for k, v in DEFAULTS.items():
            st.session_state[k] = v
        st.rerun()

# ==============================================================================
# SECTION 4 — SIDEBAR INPUTS
# ==============================================================================
st.sidebar.header("Settings")

team_size = st.sidebar.number_input(
    "Team size",
    min_value=10, max_value=5000,
    value=st.session_state["team_size"], step=10,
    help="Total number of employees commuting to this office.",
)
st.session_state["team_size"] = team_size

current_area = st.sidebar.selectbox(
    "Current office area",
    raw_df["area"].tolist(),
    index=st.session_state["current_area_idx"],
    help="The neighbourhood where your office is currently located.",
)
st.session_state["current_area_idx"] = raw_df["area"].tolist().index(current_area)

cost_per_min = st.sidebar.number_input(
    "₹ per minute of commute",
    min_value=1, max_value=50,
    value=st.session_state["cost_per_min"],
    help="Estimated employee cost per minute spent commuting (salary opportunity cost).",
)
st.session_state["cost_per_min"] = cost_per_min

# --- Scenario selector ---
st.sidebar.markdown("### Scenario")
scenario_name = st.sidebar.selectbox(
    "Scenario",
    list(SCENARIOS.keys()),
    help="Adjust rent, congestion and infra pressure with pre-set multipliers.",
)
scenario = SCENARIOS[scenario_name]
pred_tag = scenario["label"]

# --- Day-type toggle ---
st.sidebar.markdown("### Day Type (Traffic)")
day_type = st.sidebar.selectbox(
    "Day type",
    list(DAY_TYPE_MULTIPLIERS.keys()),
    help="Scales commute time and congestion for different day patterns.",
)
day_mult = DAY_TYPE_MULTIPLIERS[day_type]

# --- Weight sliders ---
st.sidebar.markdown("### Score Weights")
w_cost = st.sidebar.slider(
    "Cost weight (%)", 0, 100,
    value=st.session_state["w_cost"],
    help="How much rent and commute cost affect the final score.",
)
w_access = st.sidebar.slider(
    "Access weight (%)", 0, 100,
    value=st.session_state["w_access"],
    help="How much commute time, congestion and transit affect the score.",
)
w_infra = st.sidebar.slider(
    "Infra risk weight (%)", 0, 100,
    value=st.session_state["w_infra"],
    help="How much infrastructure reliability, flood risk and air quality affect the score.",
)
st.session_state["w_cost"] = w_cost
st.session_state["w_access"] = w_access
st.session_state["w_infra"] = w_infra

# Weight validation
total_w = w_cost + w_access + w_infra
if total_w == 0:
    st.sidebar.error("All weights are 0 — please set at least one weight above 0.")
    st.stop()
elif total_w != 100:
    st.sidebar.warning(f"Weights sum to {total_w}% (not 100%). They will be normalised automatically.")

w_cost_n   = w_cost   / total_w
w_access_n = w_access / total_w
w_infra_n  = w_infra  / total_w

# --- Optional AI explanation ---
st.sidebar.markdown("### AI Explanations")
use_watsonx = st.sidebar.checkbox(
    "Use IBM watsonx.ai for explanations",
    value=False,
    help="Calls watsonx.ai to generate richer area explanations. Falls back silently if unavailable.",
)

# ==============================================================================
# SECTION 5 — SCORING (with scenario + day-type adjustments)
# ==============================================================================
df = raw_df.copy()

# Apply scenario multipliers
df["rent_per_sqft"] = (df["rent_per_sqft"] * scenario["rent_mult"]).round(1)
df["congestion"]    = (df["congestion"]    * scenario["congestion_mult"]).clip(upper=100).round(1)
df["infra_reliability"] = (df["infra_reliability"] * scenario["infra_mult"]).clip(upper=100).round(1)

# Apply day-type multipliers
df["commute_min"]   = (df["commute_min"] * day_mult["commute"]).round(1)
df["congestion"]    = (df["congestion"]  * day_mult["congestion"]).clip(upper=100).round(1)

# Monthly commute cost per employee: commute_min * cost_per_min * 2 trips * 22 days
df["monthly_commute_cost"] = df["commute_min"] * cost_per_min * 2 * 22 * team_size / 1e6  # ₹ lakhs

# Normalise rent (lower = better → invert)
def safe_norm(series, invert=False):
    rng = series.max() - series.min()
    if rng == 0:
        return pd.Series([50.0] * len(series), index=series.index)
    n = (series - series.min()) / rng
    return 1 - n if invert else n

df["rent_norm"]    = safe_norm(df["rent_per_sqft"], invert=True)
df["commute_norm"] = safe_norm(df["commute_min"],   invert=True)
df["cost_score"]   = (df["rent_norm"] * 0.5 + df["commute_norm"] * 0.5) * 100

df["cong_norm"]    = safe_norm(df["congestion"],    invert=True)
df["transit_norm"] = safe_norm(df["transit_access"])
df["access_score"] = (df["commute_norm"] * 0.4 + df["cong_norm"] * 0.3 + df["transit_norm"] * 0.3) * 100

df["infra_norm"] = safe_norm(df["infra_reliability"])
df["flood_norm"] = safe_norm(df["flood_risk"],       invert=True)
df["air_norm"]   = safe_norm(df["air_quality"])
df["infra_score"] = (df["infra_norm"] * 0.4 + df["flood_norm"] * 0.4 + df["air_norm"] * 0.2) * 100

df["score"] = (
    df["cost_score"]   * w_cost_n +
    df["access_score"] * w_access_n +
    df["infra_score"]  * w_infra_n
).round(1)

df = df.sort_values("score", ascending=False).reset_index(drop=True)
df["rank"] = df.index + 1
df["confidence"] = df["area"].map(lambda a: AREA_CONFIDENCE.get(a, "Medium"))

# Tag for scenario-adjusted numbers
num_tag = pred_tag  # "Observed" in Base, "Predicted" in others

# ==============================================================================
# SECTION 6 — RANKED TABLE  (with tags)
# ==============================================================================
st.subheader("📊 Area Rankings")

tag_label = f"[{num_tag}]" if num_tag != "Base" else "[Observed]"
obs_note = ""
if scenario_name != "Base":
    obs_note = f" — Numbers tagged **[{num_tag}]** because scenario **{scenario_name}** is active."
if day_type != "Weekday":
    obs_note += f" Day type: **{day_type}** applied to commute and congestion."
if obs_note:
    st.caption(obs_note.strip(" —").strip())

display_cols = {
    "rank": "Rank", "area": "Area", "score": "Score",
    "rent_per_sqft": f"Rent (₹/sqft) {tag_label}",
    "commute_min": f"Commute (min) {tag_label}",
    "congestion": f"Congestion {tag_label}",
    "transit_access": "Transit [Observed]",
    "infra_reliability": f"Infra {tag_label}",
    "confidence": "Confidence",
}
st.dataframe(
    df[list(display_cols.keys())].rename(columns=display_cols).set_index("Rank"),
    use_container_width=True,
)

# ==============================================================================
# SECTION 7 — MAP
# ==============================================================================
st.subheader("🗺️ Map View")
fig_map = px.scatter_map(
    df,
    lat="lat", lon="lon",
    size="score",
    color="rank",
    color_continuous_scale="RdYlGn_r",
    hover_name="area",
    hover_data={"score": True, "rank": True, "rent_per_sqft": True, "commute_min": True},
    size_max=35,
    zoom=10,
    map_style="open-street-map",
    labels={"rank": "Rank", "score": "Score"},
)
fig_map.update_layout(margin=dict(l=0, r=0, t=0, b=0), height=420)
st.plotly_chart(fig_map, use_container_width=True)

# ==============================================================================
# SECTION 8 — BEFORE / AFTER COMPARISON
# ==============================================================================
st.subheader("🔄 Current vs Recommended")

top_area  = df.iloc[0]["area"]
curr_row  = df[df["area"] == current_area].iloc[0]
top_row   = df.iloc[0]

# Let user pick any other area to compare
other_areas = [a for a in df["area"].tolist() if a != current_area]
compare_area = st.selectbox(
    "Compare current area with:",
    [top_area] + [a for a in other_areas if a != top_area],
    help="Pick any area to compare side-by-side with your current location.",
)
comp_row = df[df["area"] == compare_area].iloc[0]

# --- Summary cards ---
col1, col2 = st.columns(2)
with col1:
    st.metric("Current area", current_area)
    st.metric("Score", curr_row["score"])
    st.metric("Avg commute", f"{curr_row['commute_min']} min")
    curr_cost = curr_row["monthly_commute_cost"]
    st.metric("Monthly commute cost", f"₹{curr_cost:.1f} L")

with col2:
    st.metric("Compare to", compare_area)
    score_delta = round(comp_row["score"] - curr_row["score"], 1)
    st.metric("Score", comp_row["score"], delta=score_delta)
    commute_delta = round(comp_row["commute_min"] - curr_row["commute_min"], 1)
    st.metric("Avg commute", f"{comp_row['commute_min']} min", delta=f"{commute_delta} min")
    comp_cost = comp_row["monthly_commute_cost"]
    cost_delta = round(comp_cost - curr_cost, 2)
    st.metric("Monthly commute cost", f"₹{comp_cost:.1f} L", delta=f"₹{cost_delta:.1f} L")

# --- Change summary cards ---
st.markdown("#### 📌 Change Summary")
chg_col1, chg_col2 = st.columns(2)
commute_change_min = round(curr_row["commute_min"] - comp_row["commute_min"], 1)
cost_change_lakh   = round(curr_cost - comp_cost, 2)
cost_change_rs     = round(cost_change_lakh * 1e6, 0)

with chg_col1:
    color = "green" if commute_change_min > 0 else ("red" if commute_change_min < 0 else "gray")
    sign  = "saves" if commute_change_min > 0 else "adds"
    st.markdown(
        f"<div style='background:#f7f8fa;border:1px solid #e5e7eb;border-radius:8px;padding:12px 16px'>"
        f"<b>Avg commute change</b><br>"
        f"<span style='font-size:1.5rem;color:{color}'>"
        f"{'▼' if commute_change_min > 0 else '▲'} {abs(commute_change_min)} min/day</span><br>"
        f"<small>Moving {sign} each employee <b>{abs(commute_change_min)} minutes</b> per day.</small>"
        f"</div>",
        unsafe_allow_html=True,
    )

with chg_col2:
    color2 = "green" if cost_change_lakh > 0 else ("red" if cost_change_lakh < 0 else "gray")
    sign2  = "saves" if cost_change_lakh > 0 else "adds"
    st.markdown(
        f"<div style='background:#f7f8fa;border:1px solid #e5e7eb;border-radius:8px;padding:12px 16px'>"
        f"<b>Monthly commute cost change</b><br>"
        f"<span style='font-size:1.5rem;color:{color2}'>"
        f"{'▼' if cost_change_lakh > 0 else '▲'} ₹{abs(cost_change_rs):,.0f}/month</span><br>"
        f"<small>Moving {sign2} the team <b>₹{abs(cost_change_lakh):.1f} L</b> per month.</small>"
        f"</div>",
        unsafe_allow_html=True,
    )

# --- Verdict line ---
if commute_change_min > 0:
    verdict = f"✅ This move gives each employee back about **{commute_change_min} minutes** a day (estimated)."
elif commute_change_min < 0:
    verdict = f"⚠️ This move adds about **{abs(commute_change_min)} minutes** to each employee's daily commute (estimated)."
else:
    verdict = "ℹ️ Commute time is similar between the two areas."
st.info(verdict)

# --- Morning vs evening commute bar chart ---
st.markdown("#### 🕗 Morning vs Evening Commute")
morning_factor = 1.15  # morning rush slightly longer
evening_factor = 1.10
commute_chart_df = pd.DataFrame({
    "Session": ["Morning", "Evening"],
    current_area: [
        round(curr_row["commute_min"] * morning_factor, 1),
        round(curr_row["commute_min"] * evening_factor, 1),
    ],
    compare_area: [
        round(comp_row["commute_min"] * morning_factor, 1),
        round(comp_row["commute_min"] * evening_factor, 1),
    ],
})
fig_commute = go.Figure()
fig_commute.add_bar(name=current_area, x=commute_chart_df["Session"], y=commute_chart_df[current_area], marker_color="#ef553b")
fig_commute.add_bar(name=compare_area, x=commute_chart_df["Session"], y=commute_chart_df[compare_area], marker_color="#00cc96")
fig_commute.update_layout(barmode="group", height=300, margin=dict(t=20, b=20), yaxis_title="Commute (min)")
st.plotly_chart(fig_commute, use_container_width=True)

# --- Full metric bar chart comparison ---
st.markdown("#### 📊 Full Metrics Comparison")
bar_df = pd.DataFrame({
    "Metric": ["Score", "Commute (min)", "Congestion", "Transit Access", "Infra Reliability"],
    current_area: [curr_row["score"], curr_row["commute_min"], curr_row["congestion"],
                   curr_row["transit_access"], curr_row["infra_reliability"]],
    compare_area: [comp_row["score"], comp_row["commute_min"], comp_row["congestion"],
                   comp_row["transit_access"], comp_row["infra_reliability"]],
})
fig_bar = go.Figure()
fig_bar.add_bar(name=current_area, x=bar_df["Metric"], y=bar_df[current_area], marker_color="#ef553b")
fig_bar.add_bar(name=compare_area, x=bar_df["Metric"], y=bar_df[compare_area], marker_color="#00cc96")
fig_bar.update_layout(barmode="group", height=320, margin=dict(t=20, b=20))
st.plotly_chart(fig_bar, use_container_width=True)

# ==============================================================================
# SECTION 9 — TOP 3 INSIGHTS  ("Why this rank")
# ==============================================================================
st.subheader("🧠 Top 3 Area Insights")

INSIGHTS = {
    "Whitefield": {
        "headline": "Whitefield is Bengaluru's established tech corridor with deep talent pool density.",
        "benefit": "Large supply of IT-ready office stock keeps rent competitive.",
        "tradeoff": "Peak-hour commutes on ITPL Road and NH-48 regularly exceed 60 minutes.",
        "assumption": "Purple Line metro extension reaches Whitefield by 2026, improving transit score.",
        "confidence": "Medium — infrastructure timelines often slip.",
    },
    "Electronic City": {
        "headline": "Electronic City offers the lowest rent in the sample, ideal for cost-driven teams.",
        "benefit": "Lowest rent per sq ft; Elevated Expressway cuts commute from south Bengaluru.",
        "tradeoff": "Limited metro access and long commutes for employees from north/central areas.",
        "assumption": "Team lives within 10 km of Electronic City or uses company buses.",
        "confidence": "Medium — heavy dependency on private transport.",
    },
    "Hebbal/North Bengaluru": {
        "headline": "Hebbal combines airport proximity with improving metro connectivity.",
        "benefit": "Best flood-risk score and reliable power; good for client-facing teams flying in.",
        "tradeoff": "Higher rent than south Bengaluru; Hebbal flyover junction is a bottleneck.",
        "assumption": "Manyata and Kirloskar Tech Park expansion continues to attract talent.",
        "confidence": "High — infrastructure investment in this corridor is well-documented.",
    },
    "Outer Ring Road (Bellandur)": {
        "headline": "ORR Bellandur sits at the cross-roads of talent but carries the highest flood risk.",
        "benefit": "Central tech belt with large talent supply from HSR, BTM, and Sarjapur.",
        "tradeoff": "Bellandur lake flooding risk is the highest in this analysis; congestion at 85/100.",
        "assumption": "BBMP lake-restoration work reduces flood exposure over a 3-year horizon.",
        "confidence": "Low — flood mitigation progress is slow and uneven.",
    },
    "Koramangala": {
        "headline": "Koramangala is Bengaluru's startup heartland with premium amenities and short commutes.",
        "benefit": "Lowest average commute time; vibrant ecosystem attracts senior product talent.",
        "tradeoff": "Highest rent tier; parking is severely constrained for a 500-person team.",
        "assumption": "Team relies on metro + walking for last-mile rather than private vehicles.",
        "confidence": "High — location advantages are structural and unlikely to change.",
    },
    "Indiranagar": {
        "headline": "Indiranagar offers the best transit access in the sample with Purple Line metro.",
        "benefit": "Top transit score (80/100); excellent retail and dining for employee experience.",
        "tradeoff": "Most expensive rent; large floor-plates for 500+ staff are hard to find.",
        "assumption": "Office space is spread across 2–3 buildings within a 500 m radius.",
        "confidence": "Medium — availability of large contiguous space is uncertain.",
    },
    "Manyata/Nagawara": {
        "headline": "Manyata Tech Park is a self-contained campus with best-in-class infra reliability.",
        "benefit": "Lowest flood risk; highest air quality; campus amenities reduce off-campus dependency.",
        "tradeoff": "Moderate transit access; employees from south Bengaluru face long commutes.",
        "assumption": "Dedicated campus shuttle network is maintained by the employer.",
        "confidence": "High — campus infrastructure is well-established.",
    },
    "Sarjapur Road": {
        "headline": "Sarjapur Road is the emerging value corridor with strong residential catchment.",
        "benefit": "Competitive rent; large residential supply nearby keeps talent acquisition costs lower.",
        "tradeoff": "Longest average commute in the sample; metro extension is not yet confirmed.",
        "assumption": "Employer subsidises commute via intercity bus tie-ups.",
        "confidence": "Low — transit improvements are speculative.",
    },
}

def get_watsonx_explanation(area_name, insight, row):
    """Attempt to call watsonx.ai; returns (text, offline_flag)."""
    api_key    = os.environ.get("WATSONX_API_KEY", "")
    wx_url     = os.environ.get("WATSONX_URL", "")
    project_id = os.environ.get("WATSONX_PROJECT_ID", "")
    model_id   = os.environ.get("WATSONX_MODEL_ID", "ibm/granite-13b-chat-v2")

    if not api_key or not wx_url or not project_id:
        return None, True  # missing creds → offline

    try:
        from ibm_watsonx_ai import APIClient, Credentials
        from ibm_watsonx_ai.foundation_models import ModelInference

        credentials = Credentials(url=wx_url, api_key=api_key)
        client = APIClient(credentials=credentials, project_id=project_id)
        model = ModelInference(model_id=model_id, api_client=client)

        prompt = (
            f"You are an urban planning advisor. In 3 short sentences explain why "
            f"{area_name} in Bengaluru is a good or bad office location choice. "
            f"Mention: benefit ({insight['benefit']}), trade-off ({insight['tradeoff']}), "
            f"and confidence ({insight['confidence']})."
        )
        result = model.generate_text(prompt=prompt, params={"max_new_tokens": 150})
        return result, False
    except Exception:
        return None, True  # any failure → offline

for i in range(min(3, len(df))):
    row = df.iloc[i]
    area_name = row["area"]
    insight = INSIGHTS.get(area_name, {
        "headline": f"{area_name} is a strong contender based on the current weights.",
        "benefit": "Scores well on the selected criteria.",
        "tradeoff": "May have localised constraints not captured in this dataset.",
        "assumption": "Sample data reflects recent 12-month averages.",
        "confidence": "Medium.",
    })
    conf_badge = {"High": "🟢", "Medium": "🟡", "Low": "🔴"}.get(
        AREA_CONFIDENCE.get(area_name, "Medium"), "🟡"
    )
    with st.expander(f"#{i+1} — {area_name}  •  Score {row['score']}  •  {conf_badge} {AREA_CONFIDENCE.get(area_name,'Medium')} confidence"):
        st.markdown(f"**{insight['headline']}**")
        st.markdown(f"- 🟢 **Benefit:** {insight['benefit']}")
        st.markdown(f"- 🟡 **Trade-off:** {insight['tradeoff']}")
        st.markdown(f"- 🔵 **Assumption:** {insight['assumption']}")
        st.markdown(f"- ⚪ **Confidence:** {insight['confidence']}")

        # Score contribution bar chart
        contrib_df = pd.DataFrame({
            "Dimension": ["Cost", "Access", "Infrastructure"],
            "Contribution": [
                round(row["cost_score"]   * w_cost_n,   1),
                round(row["access_score"] * w_access_n, 1),
                round(row["infra_score"]  * w_infra_n,  1),
            ],
        })
        fig_contrib = px.bar(
            contrib_df, x="Contribution", y="Dimension",
            orientation="h", height=180,
            color="Dimension",
            color_discrete_map={"Cost": "#3b82d4", "Access": "#7c5cd8", "Infrastructure": "#00cc96"},
            labels={"Contribution": "Score points contributed"},
        )
        fig_contrib.update_layout(showlegend=False, margin=dict(t=10, b=10, l=0, r=0))
        st.plotly_chart(fig_contrib, use_container_width=True)

        # Optional watsonx.ai explanation
        if use_watsonx:
            with st.spinner("Fetching AI explanation…"):
                ai_text, offline = get_watsonx_explanation(area_name, insight, row)
            if ai_text:
                st.markdown("**🤖 AI explanation:**")
                st.write(ai_text)
            else:
                st.caption("🔌 Generated offline — watsonx.ai unavailable or not configured.")
        else:
            st.caption("🔌 Generated offline — watsonx.ai is off.")

# ==============================================================================
# SECTION 10 — EXPORT
# ==============================================================================
st.subheader("⬇️ Export")

export_cols = ["rank", "area", "score", "cost_score", "access_score", "infra_score",
               "rent_per_sqft", "commute_min", "congestion", "transit_access",
               "infra_reliability", "flood_risk", "air_quality", "confidence",
               "monthly_commute_cost"]
export_df = df[export_cols].copy()
export_df.columns = [c.replace("_", " ").title() for c in export_df.columns]

csv_buffer = io.BytesIO()
export_df.to_csv(csv_buffer, index=False)
st.download_button(
    label="📥 Download ranked results (CSV)",
    data=csv_buffer.getvalue(),
    file_name="urbanpulse_ranked_results.csv",
    mime="text/csv",
)

# ==============================================================================
# FOOTER
# ==============================================================================
st.markdown("---")
st.caption("⚠️ Figures are estimates based on sample data, not live or official measurements.")
