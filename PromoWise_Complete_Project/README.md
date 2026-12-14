# PromoWise — Retail Promotion Planner

A small Streamlit prototype for a retail promotion and inventory alignment challenge.

## Run the project

1. Extract the ZIP file.
2. Open the extracted `PromoWise_Complete_Project` folder in VS Code.
3. Open the VS Code terminal in that folder.
4. Run the commands below (Windows PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
streamlit run app.py
```

If PowerShell blocks activation, run without activating:

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

The app opens in your browser, usually at http://localhost:8501.

## Included data

- `data/products_inventory.csv`: product prices, costs, stock, average daily sales and reorder levels by store.
- `data/customers.csv`: fictional customer profiles, store preferences, segments and loyalty tiers.
- `data/sales_transactions.csv`: fictional sales transactions linked to the customer, store and product IDs.

All included data is synthetic and intended for demonstration.

## Pages

- Overview: business snapshot and sales charts.
- Promotion planner: filter recommendations, inspect offer prices and approve/reject for planning.
- Inventory health: stock cover and inventory status.
- Customer insights: customer segment and RFM summaries.
- Data checks: data quality checks and transparent recommendation assumptions.

## How the decision rules work

- Stock cover = stock on hand / average daily units sold.
- Gross margin % = (selling price - unit cost) / selling price * 100.
- Low stock: no discount when stock is at/below reorder level or stock cover is below 10 days.
- Low margin: review rather than discount when gross margin is below 15%.
- Excess inventory: suggest a controlled clearance offer when stock cover is 45 days or more.
- Other healthy products may receive a small targeted offer.

These are explainable business rules, not a trained AI model or a proven demand forecast. The prototype should be presented honestly as a decision-support MVP. No external API key is needed.

## CSV upload

The sidebar contains an optional "Use your own CSV files" section. Upload all three files using the same column structure to replace the bundled sample data for that session.


## Display note
The dashboard metric cards use dark backgrounds with explicit light text colors,
so the numbers remain readable when Streamlit is using dark mode.
