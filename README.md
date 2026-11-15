# UrbanPulse AI — Bengaluru Office Location Advisor

## Install & Run

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. (Optional) Set up watsonx.ai credentials
cp .env.example .env   # then edit .env with your keys

# 3. Run the app
streamlit run app.py
```

The app opens at **http://localhost:8501** in your browser.

## Features

- **Scenario selector** — Base / High growth / Heavy congestion multipliers
- **Day-type toggle** — Weekday / Weekend / Monsoon day / Event day traffic scaling
- **Before-and-after comparison** — Pick any area to compare; morning/evening commute charts; green/red summary cards; verdict line
- **Why this rank** — Top-3 insights with benefit, trade-off, assumption, confidence badge, and score-contribution bar chart
- **Tags** — Every column marked Observed or Predicted; Confidence (High/Medium/Low) per area
- **One-click demo** — Loads 500 employees in Whitefield instantly; Reset button restores defaults
- **Weight validation** — Warning when sliders don't sum to 100; auto-normalises
- **Export** — Download ranked results as CSV
- **Optional AI** — Enable the watsonx.ai checkbox for richer explanations (falls back offline silently)

## Data

`data.csv` contains sample figures for 8 Bengaluru neighbourhoods.  
⚠️ All figures are estimates based on sample data, not live or official measurements.

## watsonx.ai (optional)

Enable the **"Use IBM watsonx.ai for explanations"** checkbox in the sidebar.  
Set `WATSONX_API_KEY`, `WATSONX_URL`, `WATSONX_PROJECT_ID`, and optionally `WATSONX_MODEL_ID` in `.env`.  
Install the extra dependency: `pip install ibm-watsonx-ai`
"# urbanpulse.ai" 
"# urbanpulse.ai" 
