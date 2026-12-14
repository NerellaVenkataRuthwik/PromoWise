from pathlib import Path
import pandas as pd
import numpy as np
import streamlit as st
import plotly.express as px

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

st.set_page_config(
    page_title="PromoWise | Retail Promotion Planner",
    page_icon="📊",
    layout="wide"
)

st.markdown("""
<style>
    .block-container {padding-top: 1.7rem; padding-bottom: 2rem;}
    [data-testid="stMetric"] {
        background: #252b35 !important;
        border: 1px solid #3b4655 !important;
        padding: 14px 16px !important;
        border-radius: 10px !important;
    }
    [data-testid="stMetricLabel"],
    [data-testid="stMetricLabel"] p {
        color: #cbd5e1 !important;
    }
    [data-testid="stMetricValue"],
    [data-testid="stMetricValue"] div {
        color: #ffffff !important;
    }
    [data-testid="stMetricDelta"] {
        color: #d1d5db !important;
    }
    .small-note {color: #aab4c3; font-size: 0.85rem;}
</style>
""", unsafe_allow_html=True)

@st.cache_data
def read_default_data():
    inventory = pd.read_csv(DATA_DIR / "products_inventory.csv")
    customers = pd.read_csv(DATA_DIR / "customers.csv")
    sales = pd.read_csv(DATA_DIR / "sales_transactions.csv")
    return inventory, customers, sales

def load_data():
    default_inventory, default_customers, default_sales = read_default_data()
    with st.sidebar.expander("Use your own CSV files", expanded=False):
        st.caption("Optional: upload replacements. Leave empty to use the included demo data.")
        inv_file = st.file_uploader("Products & inventory CSV", type="csv", key="inv_upload")
        cust_file = st.file_uploader("Customers CSV", type="csv", key="cust_upload")
        sales_file = st.file_uploader("Sales transactions CSV", type="csv", key="sales_upload")

    inventory = pd.read_csv(inv_file) if inv_file else default_inventory.copy()
    customers = pd.read_csv(cust_file) if cust_file else default_customers.copy()
    sales = pd.read_csv(sales_file) if sales_file else default_sales.copy()
    return inventory, customers, sales

def validate_data(inventory, customers, sales):
    required = {
        "inventory": {"store_id","store_name","city","product_id","product_name","category",
                      "selling_price_inr","unit_cost_inr","stock_on_hand","avg_daily_units_sold","reorder_level"},
        "customers": {"customer_id","preferred_store_id","customer_segment","avg_monthly_spend_inr"},
        "sales": {"invoice_id","sale_date","customer_id","store_id","product_id","quantity",
                  "unit_price_inr","sales_amount_inr"}
    }
    for name, frame in [("inventory",inventory),("customers",customers),("sales",sales)]:
        missing = required[name] - set(frame.columns)
        if missing:
            raise ValueError(f"{name} CSV is missing required columns: {', '.join(sorted(missing))}")

def prepare(inventory, customers, sales):
    inv = inventory.copy()
    cust = customers.copy()
    tx = sales.copy()

    numeric_inv = ["selling_price_inr","unit_cost_inr","stock_on_hand","avg_daily_units_sold","reorder_level"]
    for col in numeric_inv:
        inv[col] = pd.to_numeric(inv[col], errors="coerce")
    for col in ["quantity","unit_price_inr","sales_amount_inr"]:
        tx[col] = pd.to_numeric(tx[col], errors="coerce")
    tx["sale_date"] = pd.to_datetime(tx["sale_date"], errors="coerce")

    inv = inv.dropna(subset=numeric_inv + ["product_id","store_id"])
    cust = cust.dropna(subset=["customer_id","preferred_store_id","customer_segment"])
    tx = tx.dropna(subset=["sale_date","customer_id","store_id","product_id","quantity","sales_amount_inr"])
    tx = tx[(tx["quantity"] > 0) & (tx["sales_amount_inr"] > 0)]
    inv["avg_daily_units_sold"] = inv["avg_daily_units_sold"].clip(lower=0.1)

    inv["gross_margin_pct"] = (
        (inv["selling_price_inr"] - inv["unit_cost_inr"]) /
        inv["selling_price_inr"].replace(0, np.nan) * 100
    ).fillna(0).round(1)
    inv["stock_cover_days"] = (inv["stock_on_hand"] / inv["avg_daily_units_sold"]).round(1)

    def decision(row):
        if row["stock_on_hand"] <= row["reorder_level"] or row["stock_cover_days"] < 10:
            return pd.Series(["Avoid promotion", 0, "Stock is near or below its replenishment threshold. Protect availability.", "High"])
        if row["gross_margin_pct"] < 15:
            return pd.Series(["Margin review", 0, "The current gross margin is too narrow for a discount-led campaign.", "Moderate"])
        if row["stock_cover_days"] >= 45:
            discount = min(20, max(5, int((row["stock_cover_days"] - 30) / 3)),
                           max(0, int(row["gross_margin_pct"] * 0.40)))
            return pd.Series(["Clear excess stock", discount, "Stock cover is high. A controlled offer may improve sell-through.", "Low"])
        if row["stock_cover_days"] >= 18 and row["gross_margin_pct"] >= 25:
            discount = min(8, max(3, int(row["gross_margin_pct"] * 0.20)))
            return pd.Series(["Targeted loyalty offer", discount, "Inventory is adequate and margin allows a limited customer offer.", "Low"])
        return pd.Series(["Small test offer", min(5, max(0, int(row["gross_margin_pct"] * 0.15))),
                          "Use a small, measured offer and review its performance.", "Low"])

    inv[["recommended_action","suggested_discount_pct","reason","risk_level"]] = inv.apply(decision, axis=1)
    inv["offer_price_inr"] = (
        inv["selling_price_inr"] * (1 - inv["suggested_discount_pct"] / 100)
    ).round(2)
    inv["profit_after_discount_inr"] = (inv["offer_price_inr"] - inv["unit_cost_inr"]).round(2)
    inv["inventory_status"] = np.select(
        [inv["stock_cover_days"] < 10, inv["stock_cover_days"] >= 45],
        ["Low stock", "Excess stock"], default="Healthy"
    )

    tx["sale_date"] = pd.to_datetime(tx["sale_date"])
    latest_date = tx["sale_date"].max()
    rfm = tx.groupby("customer_id").agg(
        recency_days=("sale_date", lambda x: int((latest_date - x.max()).days)),
        purchase_count=("invoice_id","nunique"),
        total_spend_inr=("sales_amount_inr","sum"),
        units_purchased=("quantity","sum")
    ).reset_index()
    rfm = rfm.merge(cust, on="customer_id", how="left")
    rfm["total_spend_inr"] = rfm["total_spend_inr"].round(2)

    return inv, cust, tx, rfm

st.sidebar.title("PromoWise")
st.sidebar.caption("Retail promotion planning")
try:
    inventory_raw, customers_raw, sales_raw = load_data()
    validate_data(inventory_raw, customers_raw, sales_raw)
    inventory, customers, sales, rfm = prepare(inventory_raw, customers_raw, sales_raw)
except Exception as exc:
    st.error(f"Could not load the data: {exc}")
    st.info("Use the three CSV files included in the data folder. See README.md for required column names.")
    st.stop()

page = st.sidebar.radio(
    "Pages",
    ["Overview", "Promotion planner", "Inventory health", "Customer insights", "Data checks"]
)
st.sidebar.divider()
st.sidebar.markdown("**Data in this project**")
st.sidebar.caption(f"{len(inventory):,} store-product inventory rows")
st.sidebar.caption(f"{len(customers):,} customer records")
st.sidebar.caption(f"{len(sales):,} sales transactions")
st.sidebar.caption("All included records are synthetic.")

st.title("PromoWise")
st.caption("A practical retail planning tool for matching promotions to customer demand, stock and margin.")

if page == "Overview":
    total_sales = sales["sales_amount_inr"].sum()
    stock_risk = int((inventory["inventory_status"] == "Low stock").sum())
    excess = int((inventory["inventory_status"] == "Excess stock").sum())
    campaign_count = int((inventory["suggested_discount_pct"] > 0).sum())

    a,b,c,d = st.columns(4)
    a.metric("Recorded sales", f"₹{total_sales:,.0f}")
    b.metric("Customers", f"{customers['customer_id'].nunique():,}")
    c.metric("Low-stock alerts", f"{stock_risk:,}")
    d.metric("Offer opportunities", f"{campaign_count:,}")

    left,right = st.columns(2)
    with left:
        daily = sales.groupby("sale_date",as_index=False)["sales_amount_inr"].sum()
        fig = px.line(daily, x="sale_date", y="sales_amount_inr", title="Daily sales value")
        fig.update_layout(xaxis_title="", yaxis_title="Sales (₹)", margin=dict(t=50,b=10))
        st.plotly_chart(fig, use_container_width=True)
    with right:
        category_sales = sales.merge(inventory[["product_id","category"]].drop_duplicates(),on="product_id",how="left")
        category_sales = category_sales.groupby("category",as_index=False)["sales_amount_inr"].sum()
        fig = px.bar(category_sales, x="category", y="sales_amount_inr", title="Sales by product category")
        fig.update_layout(xaxis_title="", yaxis_title="Sales (₹)", margin=dict(t=50,b=10))
        st.plotly_chart(fig, use_container_width=True)

    st.subheader("Items to review")
    attention = inventory[inventory["recommended_action"].isin(["Avoid promotion","Clear excess stock","Margin review"])]
    st.dataframe(attention[["city","product_name","stock_on_hand","stock_cover_days",
                            "gross_margin_pct","recommended_action","risk_level"]],
                 use_container_width=True, hide_index=True)
    st.caption("The sample figures are generated for demonstration. They are not forecasts or guaranteed campaign outcomes.")

elif page == "Promotion planner":
    st.subheader("Promotion recommendations")
    f1,f2,f3 = st.columns(3)
    cities = ["All"] + sorted(inventory["city"].dropna().unique().tolist())
    cats = ["All"] + sorted(inventory["category"].dropna().unique().tolist())
    actions = ["All"] + sorted(inventory["recommended_action"].unique().tolist())
    city = f1.selectbox("Store location", cities)
    category = f2.selectbox("Category", cats)
    action = f3.selectbox("Recommendation", actions)

    view = inventory.copy()
    if city != "All": view = view[view["city"] == city]
    if category != "All": view = view[view["category"] == category]
    if action != "All": view = view[view["recommended_action"] == action]

    display_cols = ["store_name","product_name","category","stock_on_hand","stock_cover_days",
                    "gross_margin_pct","recommended_action","suggested_discount_pct",
                    "offer_price_inr","profit_after_discount_inr","risk_level"]
    st.dataframe(view[display_cols], use_container_width=True, hide_index=True)
    st.download_button("Export filtered recommendations",
                       view[display_cols].to_csv(index=False).encode("utf-8"),
                       "promowise_recommendations.csv","text/csv")

    eligible = view[view["suggested_discount_pct"] > 0]
    if not eligible.empty:
        st.subheader("Review a campaign")
        eligible = eligible.reset_index(drop=True)
        labels = [f"{r.product_name} — {r.city} ({r.store_id})" for r in eligible.itertuples()]
        selected = st.selectbox("Choose a product and store", labels)
        row = eligible.iloc[labels.index(selected)]
        st.markdown(f"**Suggested offer: {int(row.suggested_discount_pct)}% off {row.product_name}**")
        st.write(row.reason)
        st.write(f"Regular price: ₹{row.selling_price_inr:.2f} · Offer price: ₹{row.offer_price_inr:.2f} · "
                 f"Estimated gross profit per unit after discount: ₹{row.profit_after_discount_inr:.2f}")
        st.caption(f"Target segment to consider: {row.category} shoppers at {row.city}. Customer targeting is based on the segment data; validate the audience before launch.")
        key = f"{row.store_id}_{row.product_id}"
        if "campaign_status" not in st.session_state:
            st.session_state.campaign_status = {}
        current = st.session_state.campaign_status.get(key, "Pending review")
        st.info(f"Campaign status: {current}")
        x,y = st.columns(2)
        if x.button("Approve for planning", type="primary", use_container_width=True):
            st.session_state.campaign_status[key] = "Approved for planning"
            st.rerun()
        if y.button("Reject recommendation", use_container_width=True):
            st.session_state.campaign_status[key] = "Rejected"
            st.rerun()
    else:
        st.info("No discount-eligible products match the selected filters.")

elif page == "Inventory health":
    st.subheader("Inventory health by store")
    c1,c2,c3 = st.columns(3)
    c1.metric("Low stock", int((inventory.inventory_status=="Low stock").sum()))
    c2.metric("Healthy", int((inventory.inventory_status=="Healthy").sum()))
    c3.metric("Excess stock", int((inventory.inventory_status=="Excess stock").sum()))
    city = st.selectbox("Filter city", ["All"]+sorted(inventory.city.unique().tolist()))
    view = inventory if city=="All" else inventory[inventory.city==city]
    fig = px.bar(view, x="product_name", y="stock_cover_days", color="inventory_status",
                 facet_col="city" if city=="All" else None, title="Estimated stock cover (days)")
    fig.update_layout(xaxis_title="", yaxis_title="Days of stock cover")
    st.plotly_chart(fig, use_container_width=True)
    st.dataframe(view[["store_name","product_name","stock_on_hand","avg_daily_units_sold",
                       "reorder_level","stock_cover_days","inventory_status"]],
                 use_container_width=True, hide_index=True)
    st.caption("Stock cover = stock on hand ÷ average daily units sold. It is a planning indicator, not a replenishment forecast.")

elif page == "Customer insights":
    st.subheader("Customer purchasing profile")
    seg = rfm.groupby("customer_segment",as_index=False).agg(
        customers=("customer_id","nunique"),
        average_spend=("total_spend_inr","mean"),
        average_orders=("purchase_count","mean")
    )
    left,right = st.columns(2)
    with left:
        fig = px.bar(seg,x="customer_segment",y="customers",title="Customers by segment")
        fig.update_layout(xaxis_title="",yaxis_title="Customers")
        st.plotly_chart(fig,use_container_width=True)
    with right:
        fig = px.bar(seg,x="customer_segment",y="average_spend",title="Average recorded spend by segment")
        fig.update_layout(xaxis_title="",yaxis_title="Average spend (₹)")
        st.plotly_chart(fig,use_container_width=True)
    st.markdown("**Customer activity**")
    st.dataframe(rfm.sort_values("total_spend_inr",ascending=False)[
        ["customer_id","customer_name","city","customer_segment","recency_days",
         "purchase_count","total_spend_inr","loyalty_tier"]],
        use_container_width=True,hide_index=True)
    st.caption("Segments are supplied in the fictional customer master file. RFM metrics are calculated from the included transactions.")

elif page == "Data checks":
    st.subheader("Data quality and assumptions")
    checks = pd.DataFrame([
        ["Inventory rows",len(inventory), "One row per product per store"],
        ["Unique products",inventory.product_id.nunique(), "Product IDs in inventory"],
        ["Unique stores",inventory.store_id.nunique(), "Store IDs in inventory"],
        ["Customer records",len(customers), "Customer master records"],
        ["Sales transactions",len(sales), "Transaction line records"],
        ["Missing customer IDs in sales",int(sales.customer_id.isna().sum()), "Should be zero after cleaning"],
        ["Non-positive sales quantities",int((sales.quantity<=0).sum()), "Should be zero after cleaning"],
    ],columns=["Check","Result","Meaning"])
    st.dataframe(checks,use_container_width=True,hide_index=True)
    st.subheader("How recommendations are calculated")
    st.markdown("""
    - **Stock cover:** stock on hand divided by average daily units sold.
    - **Gross margin:** (selling price − unit cost) divided by selling price.
    - **Low-stock protection:** no discount is suggested when stock is at/below reorder level or stock cover is under 10 days.
    - **Excess inventory:** products with at least 45 days of stock cover may receive a clearance recommendation.
    - **Margin guardrail:** products with gross margin below 15% are sent for review.
    - **Discount cap:** suggested discounts are limited by a conservative share of gross margin.

    This is a transparent rule-based decision-support prototype. It does not use a trained forecasting model or claim guaranteed sales uplift.
    """)
    st.subheader("Included source files")
    for file in ["products_inventory.csv","customers.csv","sales_transactions.csv"]:
        st.write(f"• `data/{file}`")

st.divider()
st.caption("PromoWise · Hackathon prototype · Fictional sample data · Manager review required before any real campaign.")
