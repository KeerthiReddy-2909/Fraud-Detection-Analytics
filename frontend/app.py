import os
import pandas as pd
import plotly.express as px
import requests
import streamlit as st

st.set_page_config(page_title="FraudShield", page_icon="🛡️", layout="wide")
API_URL = os.getenv("API_URL", "http://localhost:8000/api/v1")

st.markdown("""<style>
 .stApp {background: radial-gradient(circle at 15% 10%,#243b6b 0,#101728 40%,#080d18 100%);color:#edf2ff}
 [data-testid='stMetric'] {background:rgba(255,255,255,.08);border:1px solid rgba(151,190,255,.2);padding:18px;border-radius:14px}
 .block-container {padding-top:2rem}.stButton>button {border-radius:9px;background:#4f8cff;color:white;border:0}
</style>""", unsafe_allow_html=True)

def request(method, path, **kwargs):
    headers = kwargs.pop("headers", {})
    if st.session_state.get("token"): headers["Authorization"] = f"Bearer {st.session_state.token}"
    return requests.request(method, f"{API_URL}{path}", headers=headers, timeout=20, **kwargs)

def error_message(response):
    """Return a readable API error even when a proxy/server returns HTML text."""
    try:
        return response.json().get("detail", response.text)
    except ValueError:
        return response.text or f"API request failed (HTTP {response.status_code}). Check that the backend is running."

def sign_in():
    st.title("🛡️ FraudShield")
    st.caption("Intelligent fraud detection and transaction intelligence")
    login, signup = st.tabs(["Sign in", "Create account"])
    with login:
        with st.form("login"):
            email = st.text_input("Email"); password = st.text_input("Password", type="password")
            if st.form_submit_button("Sign in", use_container_width=True):
                r = requests.post(f"{API_URL}/auth/login", data={"username": email, "password": password}, timeout=20)
                if r.ok:
                    st.session_state.token = r.json()["access_token"]
                    st.rerun()
                else:
                    st.error(error_message(r))
    with signup:
        with st.form("signup"):
            name = st.text_input("Full name"); email = st.text_input("Email", key="newemail"); password = st.text_input("Password (8+ characters)", type="password", key="newpass")
            if st.form_submit_button("Create account", use_container_width=True):
                r = requests.post(f"{API_URL}/auth/register", json={"full_name": name, "email": email, "password": password}, timeout=20)
                if r.ok: st.session_state.token = r.json()["access_token"]; st.rerun()
                else: st.error(error_message(r))

def dashboard():
    st.sidebar.title("🛡️ FraudShield")
    page = st.sidebar.radio("Navigation", ["Fraud Detection Dashboard", "Transactions", "Fraud Prediction", "Data cleaning & EDA", "Data upload", "Model training", "Reports & alerts", "Admin"])
    if st.sidebar.button("Sign out"): st.session_state.pop("token"); st.rerun()
    if page == "Fraud Detection Dashboard":
        r = request("GET", "/dashboard")
        if not r.ok: st.error("Could not reach the API."); return
        d = r.json(); st.title("Fraud intelligence overview"); st.caption("Live risk posture across your transaction estate")
        cols = st.columns(4)
        cols[0].metric("Total transactions", f"{d['total_transactions']:,}")
        cols[1].metric("Fraud confirmed", f"{d['fraud_transactions']:,}")
        cols[2].metric("Fraud rate", f"{d['fraud_percentage']}%")
        cols[3].metric("Revenue monitored", f"${d['total_revenue']:,.2f}")
        trend = pd.DataFrame(d["trend"])
        if not trend.empty:
            st.plotly_chart(px.line(trend, x="date", y=["transactions", "fraud"], markers=True, title="Transaction & fraud trend", template="plotly_dark"), use_container_width=True)
        else: st.info("Upload transactions to populate trends and analytics.")
        transaction_response = request("GET", "/transactions")
        if transaction_response.ok:
            frame = pd.DataFrame(transaction_response.json())
            if not frame.empty:
                chart_left, chart_right = st.columns(2)
                with chart_left:
                    labels = frame["is_fraud"].fillna(False).map({True: "Fraud", False: "Normal"})
                    st.plotly_chart(px.pie(names=labels, hole=.55, title="Fraud distribution", template="plotly_dark"), use_container_width=True)
                with chart_right:
                    st.plotly_chart(px.bar(frame.groupby("location", as_index=False)["amount"].sum().sort_values("amount", ascending=False).head(10), x="location", y="amount", title="Transaction value by location", template="plotly_dark"), use_container_width=True)
                st.plotly_chart(px.scatter(frame, x="amount", y="customer_age" if "customer_age" in frame else "id", color="risk", hover_data=["merchant", "location"], title="Risk-pattern scatter plot", template="plotly_dark"), use_container_width=True)
    elif page == "Transactions":
        st.title("Transaction explorer")
        r = request("GET", "/transactions")
        if r.ok:
            frame = pd.DataFrame(r.json())
            query = st.text_input("Search merchant, location, or device")
            if query and not frame.empty: frame = frame[frame.astype(str).apply(lambda x: x.str.contains(query, case=False).any(), axis=1)]
            st.dataframe(frame, use_container_width=True, hide_index=True)
            if not frame.empty: st.plotly_chart(px.histogram(frame, x="amount", color="risk", title="Amount distribution", template="plotly_dark"), use_container_width=True)
        else: st.error(r.text)
    elif page == "Fraud Prediction":
        st.title("Real-time fraud prediction")
        with st.form("prediction"):
            a,b,c = st.columns(3)
            payload = {"amount": a.number_input("Amount", min_value=0.01, value=100.0), "transaction_type": b.selectbox("Transaction type", ["card", "transfer", "cash_withdrawal", "online"]), "location": c.text_input("Location", "Mumbai"), "device": a.text_input("Device", "mobile"), "customer_age": b.number_input("Customer age", 18, 120, 32), "payment_method": c.selectbox("Payment method", ["card", "upi", "bank_transfer", "wallet"]), "merchant": a.text_input("Merchant", "Retailer")}
            submitted = st.form_submit_button("Assess risk", use_container_width=True)
        if submitted:
            r = request("POST", "/predict", json=payload)
            if r.ok:
                p = r.json(); st.metric("Fraud probability", f"{p['fraud_probability']:.1%}")
                if p["fraud"]:
                    st.warning(f"{p['risk_level']} risk — {p['suggested_action']}")
                else:
                    st.success(f"{p['risk_level']} risk — {p['suggested_action']}")
                st.caption(f"Scored by: {p['model_name']} | confidence {p['confidence_score']:.1%}")
            else: st.error(r.text)
    elif page == "Data upload":
        st.title("Dataset management")
        st.caption("Required: amount, transaction_type, location, device, customer_age, payment_method, merchant. Optional: is_fraud.")
        file = st.file_uploader("Upload CSV", type="csv")
        if file and st.button("Ingest dataset"):
            r = request("POST", "/transactions/upload", files={"file": (file.name, file.getvalue(), "text/csv")})
            if r.ok:
                st.success(f"Uploaded {r.json()['uploaded']} records")
            else:
                st.error(error_message(r))
    elif page == "Data cleaning & EDA":
        st.title("Data quality & exploratory analysis")
        left, right = st.columns(2)
        with left:
            if st.button("Run cleaning analysis", use_container_width=True):
                r = request("POST", "/analytics/clean")
                if r.ok:
                    result = r.json(); st.metric("Clean rows", result["rows_after"], f"from {result['rows_before']}")
                    st.dataframe(pd.DataFrame(result["steps"]), use_container_width=True, hide_index=True)
                else: st.error(error_message(r))
        with right:
            if st.button("Generate EDA", use_container_width=True):
                r = request("GET", "/analytics/eda")
                if r.ok:
                    result = r.json(); st.json(result["summary"])
                    locations = pd.DataFrame(result["locations"])
                    if not locations.empty: st.plotly_chart(px.bar(locations, x="label", y="count", title="Transactions by location", template="plotly_dark"), use_container_width=True)
                else: st.error(error_message(r))
    else:
        if page == "Model training":
            st.title("Model comparison & selection")
            st.caption("Trains Logistic Regression, Decision Tree, Random Forest, and Gradient Boosting with SMOTE balancing.")
            if st.button("Train and select best model", type="primary"):
                r = request("POST", "/models/train")
                if r.ok:
                    result = r.json(); st.success(f"Best model: {result['model_name']} ({result['samples']} labelled samples)")
                    st.dataframe(pd.DataFrame(result["comparison"]), use_container_width=True, hide_index=True)
                    st.plotly_chart(px.line(pd.DataFrame(result["roc_curve"]), x="fpr", y="tpr", title="ROC Curve", template="plotly_dark"), use_container_width=True)
                    st.write("Confusion matrix", result["confusion_matrix"])
                else: st.error(error_message(r))
        elif page == "Reports & alerts":
            st.title("Reports & risk alerts")
            period = st.selectbox("Report period", ["daily", "weekly", "monthly"])
            if st.button("Generate report"):
                r = request("GET", f"/analytics/report/{period}")
                if r.ok: st.json(r.json())
                else: st.error(error_message(r))
            st.subheader("Export transactions")
            for fmt, label in [("csv", "CSV"), ("excel", "Excel"), ("pdf", "PDF")]:
                r = request("GET", f"/transactions/export/{fmt}")
                if r.ok: st.download_button(f"Download {label}", r.content, f"transactions.{ 'xlsx' if fmt == 'excel' else fmt}")
            alerts_response = request("GET", "/alerts")
            if alerts_response.ok: st.dataframe(pd.DataFrame(alerts_response.json()), use_container_width=True, hide_index=True)
        else:
            st.title("Administration")
            r = request("GET", "/admin/users")
            if r.ok: st.dataframe(pd.DataFrame(r.json()), use_container_width=True, hide_index=True)
            else: st.info("Admin panel access is available to the first registered administrator.")
            logs_response = request("GET", "/admin/logs")
            if logs_response.ok: st.dataframe(pd.DataFrame(logs_response.json()), use_container_width=True, hide_index=True)

if "token" not in st.session_state: sign_in()
else: dashboard()
