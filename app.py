import streamlit as st
import pandas as pd
from ai_summary import generate_ai_summary
from pdf_generator import create_quote_pdf
from renewal import (calculate_icr,calculate_market_rollover)

from pricing import (
    load_rate_card,
    calculate_group_premium,
    apply_minimum_premium,
    apply_gst,
)

# -----------------------------
# Page Config
# -----------------------------
st.set_page_config(
    page_title="SMB Group Health Quoter",
    page_icon="🏥",
    layout="wide"
)
st.markdown("""
<style>
.stApp {
    background-color: #F8FAFC;
}

div[data-testid="stMetric"] {
    background: white;
    border-radius: 12px;
    padding: 15px;
    border: 1px solid #E2E8F0;
}

.stButton>button {
    background-color: #2563EB;
    color: white;
    border-radius: 10px;
    border: none;
}

.stButton>button:hover {
    background-color: #1D4ED8;
}
</style>
""", unsafe_allow_html=True)

st.title("🏥 SMB Group Health Insurance Quoting Tool")
st.caption("Meridian General Insurance Partner Portal")

# -----------------------------
# Load Rate Card Once
# -----------------------------
@st.cache_resource
def get_rate_card():
    return load_rate_card()

rate_card = get_rate_card()

# -----------------------------
# Sidebar
# -----------------------------
st.sidebar.header("Quote Details")

company_name = st.sidebar.text_input(
    "Company Name",
    placeholder="Enter the Company Name"
)

case_type = st.sidebar.selectbox(
    "Case Type (Fresh/Renewal/Market Rollover)",
    ["Fresh", "Renewal","Market Rollover"]
)

construct = st.sidebar.selectbox(
    "Construct (E/ESC/ESCP)",
    ["E", "ESC", "ESCP"]
)
pricing_basis = st.sidebar.radio(
    "Pricing Basis",
    [
        "Policy Level (Same Sum Insured for All Members)",
        "Member-wise (Read from Census)"
    ]
)
if pricing_basis == "Policy Level (Same Sum Insured for All Members)":
        sum_insured = st.sidebar.selectbox(
    "Policy Sum Insured",
    [
        100000,
        200000,
        300000,
        500000,
        750000,
        1000000,
    ])
else:
    sum_insured = None
    st.sidebar.info("Sum Insured will be read from the uploaded census.")

st.sidebar.divider()

# -----------------------------
# Coverage Options
# -----------------------------
st.sidebar.subheader("Coverage")

coverage_options = {}

coverage_options["Sum Insured Basis"] = st.sidebar.selectbox(
    "Sum Insured Basis",
    [
        "Floater (default)",
        "Non-floater",
    ],
)
coverage_options["Room Rent"] = st.sidebar.selectbox(
    "Room Rent",
    [
        "No capping (default)",
        "1% / 2% (normal / ICU)",
        "Single private room cap",
    ],
)

coverage_options["Co-pay"] = st.sidebar.selectbox(
    "Co-pay",
    [
        "Nil (default)",
        "10% co-pay",
        "20% co-pay",
    ],
)

coverage_options["Maternity"] = st.sidebar.selectbox(
    "Maternity",
    [
        "Included — normal & C-section ₹40k (default)",
        "Excluded",
        "Enhanced — ₹1,00,000 limit",
    ],
)

coverage_options["Pre-existing diseases"] = st.sidebar.selectbox(
    "PED",
    [
        "2-year waiting (default)",
        "Day-1 PED cover",
    ],
)

coverage_options["Initial waiting"] = st.sidebar.selectbox(
    "Initial Waiting",
    [
        "30-day waiting (default)",
        "Waive 30-day waiting",
    ],
)

coverage_options["Disease-wise sub-limits"] = st.sidebar.selectbox(
    "Disease-wise Sub-limit",
    [
        "Not Applied",
        "Applied",
    ],
)

coverage_options["Corporate buffer"] = st.sidebar.selectbox(
    "Corporate Buffer",
    [
        "Not Added",
        "Added",
    ],
)

coverage_options["OPD"] = st.sidebar.selectbox(
    "OPD",
    [
        "No OPD",
        "5000",
        "10000",
        "15000",
    ],
)

st.sidebar.divider()

# -----------------------------
# Upload Files
# -----------------------------
census_file = st.file_uploader(
    "Upload Member Census",
    type=["csv"]
)

claims_file = None

if case_type == "Renewal":
    claims_file = st.file_uploader(
        "Upload Claims CSV",
        type=["csv"]
    )

elif case_type == "Market Rollover":
    claims_file = st.file_uploader("Upload Claims CSV", type=["csv"])
    previous_premium = st.number_input(
        "Previous Annual Premium (₹)",
        min_value=0.0,
        step=1000.0,
    )

st.divider()

st.subheader("Quote Summary")

if census_file is None:
    st.info("Upload the Member Census CSV to begin.")
    st.stop()

# -----------------------------
# Read Census
# -----------------------------
try:
    census_df = pd.read_csv(census_file)
except:
    census_df = pd.read_csv(census_file, header=2)

st.success(f"Loaded {len(census_df)} records")

# ---------------------------------------------------
# Generate Quote
# ---------------------------------------------------

st.divider()

generate_quote = st.button(
    "🚀 Generate Quote",
    type="primary",
    use_container_width=True
)
if not company_name.strip():
    st.error("Please enter the Proposed Insured / Company Name.")
    st.stop()

if generate_quote:

    with st.spinner("Calculating premium..."):

        try:

            # ----------------------------------------
            # Group Premium
            # ----------------------------------------

            result = calculate_group_premium(
                census_df=census_df,
                coverage_options=coverage_options,
                construct=construct,
                pricing_basis=pricing_basis,
                policy_sum_insured=sum_insured,
                rate_card=rate_card
            )

            member_count = result["member_count"]
            base_premium = result["base_premium"]
            net_premium = result["net_premium"]

            if member_count == 0:
                st.error("No eligible members found.")
                st.stop()

            average_rack_rate = base_premium / member_count

            adjusted_premium = apply_minimum_premium(
                premium=net_premium,
                member_count=member_count,
                construct=construct,
                average_rack_rate=average_rack_rate
            )

            gst = apply_gst(adjusted_premium)
            gst_amount = gst["gst_amount"]
            # print("Adjusted Premium:", adjusted_premium)
            # print("GST:", gst_amount)
            # print("Final Premium:", final_premium)
            final_premium = gst["total_with_gst"]

# ----------------------------------------
# Market Rollover Pricing
# ----------------------------------------

            if case_type == "Market Rollover":

    # ---------- Claims <= 4 Lakh ----------
                if claims_file is None:
                    st.error("Please upload the Claims CSV.")
                    st.stop()

                claims_df = pd.read_csv(claims_file, header=1)
                annual_claims, _, _ = calculate_icr(claims_df,adjusted_premium)
                print("=" * 50)
                print("Annual Claims:", annual_claims)
                print("Previous Premium:", previous_premium)
                print("=" * 50)

                if annual_claims <= 400000:
                    if adjusted_premium <= annual_claims:
                        premium_before_gst = adjusted_premium
                        pricing_method = "Facility Rate (Pilot)"
                    else:
                        premium_before_gst = adjusted_premium
                        pricing_method = "Facility Rate"

    # ---------- Claims > 4 Lakh ----------
                else:
                    premium_before_gst, pricing_method = calculate_market_rollover(
                        annual_claims,
                        previous_premium,
                        member_count,
                        adjusted_premium,
                        )
                gst = apply_gst(premium_before_gst)
                gst_amount = gst["gst_amount"]
                final_premium = gst["total_with_gst"]

            # ----------------------------------------
            # Metrics
            # ----------------------------------------

            c1, c2, c3 = st.columns(3)

            with c1:
                st.metric(
                    "Lives Covered",
                    member_count
                )

                st.metric(
                    "Base Premium",
                    f"Rs. {base_premium:,.0f}"
                )

            with c2:

                st.metric(
                    "Net Premium",
                    f"Rs. {net_premium:,.0f}"
                )

                st.metric(
                    "Premium After Floor",
                    f"Rs. {adjusted_premium:,.0f}"
                )

            with c3:

                st.metric(
                    "GST",
                    f"Rs. {gst_amount:,.0f}"
                )

                st.metric(
                    "Final Premium",
                    f"Rs. {final_premium:,.0f}"
                )
            if case_type == "Market Rollover":
                st.info(f"Pricing Method: {pricing_method}")
                st.metric("Market Rollover Premium (Before GST)",f"Rs. {premium_before_gst:,.0f}")            

            # ----------------------------------------
            # Premium Breakdown
            # ----------------------------------------

            with st.expander("Premium Breakdown", expanded=True):
                summary = pd.DataFrame({
                    "Metric": [
                        "Members",
                        "Base Premium",
                        "Net Premium",
                        "Premium After Floor",
                        "GST",
                        "Final Premium",
                    ],
                    "Value": [
                        str(member_count),
                        f"Rs. {base_premium:,.2f}",
                        f"Rs. {net_premium:,.2f}",
                        f"Rs. {adjusted_premium:,.2f}",
                        f"Rs. {gst_amount:,.2f}",
                        f"Rs. {final_premium:,.2f}",
                    ],
                })
                

                st.dataframe(
                    summary,
                    width="stretch",
                    hide_index=True
                    )

            # ----------------------------------------
            # Eligibility Checks
            # ----------------------------------------

            st.subheader("Eligibility Checks")

            warnings = []

            if member_count < 5:
                warnings.append("⚠ Minimum employee count is 5")

            if member_count < 15:
                warnings.append(
                    "Group size is below the standard facility requirement of 15 lives. Subject to Insurer underwriting approval."
                )

            if member_count > 1000:
                warnings.append(
                    "Group exceeds facility limit (1000 lives)"
                )

            if len(warnings) == 0:
                st.success("Group satisfies facility eligibility.")

            else:

                for warning in warnings:
                    st.warning(warning)

            # ----------------------------------------
            # Renewal Analysis
            # ----------------------------------------

            if case_type == "Renewal":

                st.divider()
                st.subheader("Renewal Analysis")

                if claims_file is not None:

                    claims_df = pd.read_csv(claims_file, header=1)

                    total_claims, icr, loading = calculate_icr(
                        claims_df,
                        final_premium,
                    )

                    col1, col2, col3 = st.columns(3)

                    col1.metric(
                        "Claims Paid",
                        f"Rs.{total_claims:,.0f}"
                    )

                    col2.metric(
                        "ICR",
                        f"{icr:.1f}%"
                    )

                    col3.metric(
                        "Renewal Loading",
                        str(loading)
                    )

                    if loading == "REFER":
                        st.error("High claims ratio. Refer to underwriting.")
                    else:
                        renewal_premium = final_premium * (1 + loading / 100)

                        st.success(
                            f"Suggested Renewal Premium: Rs.{renewal_premium:,.0f}"
                        )


            # ----------------------------------------
            # AI Insights
            # ----------------------------------------

            st.divider()
            st.subheader("Sales Assistant Recommendations")

            analysis = generate_ai_summary(
                member_count=member_count,
                construct=construct,
                sum_insured=sum_insured,
                base_premium=base_premium,
                net_premium=net_premium,
                final_premium=final_premium,
                coverage_options=coverage_options,
            )

            st.markdown("### Key Insights")

            for item in analysis["insights"]:
                st.success(item)

            st.markdown("### Recommendations")

            for item in analysis["recommendations"]:
                st.info(item)

            # ----------------------------------------
            # PDF Download
            # ----------------------------------------

            eligibility_messages = []

            if len(warnings) == 0:
                eligibility_messages.append("Eligible")
            else:
                eligibility_messages.extend(warnings)
            
            print("=" * 50)
            print("Base Premium     :", base_premium)
            print("Net Premium      :", net_premium)
            print("Adjusted Premium :", adjusted_premium)
            print("Premium Before GST:", premium_before_gst if case_type == "Market Rollover" else adjusted_premium)
            print("GST Amount       :", gst_amount)
            print("Final Premium    :", final_premium)
            print("=" * 50)

            create_quote_pdf(
                "quote.pdf",
                case_type,
                company_name,
                member_count,
                construct,
                sum_insured,
                base_premium,
                net_premium,
                adjusted_premium,
                gst_amount,
                final_premium,
                coverage_options,
                eligibility_messages,
                analysis,
                 # -------- Market Rollover --------
                pricing_method=pricing_method if case_type == "Market Rollover" else None,
                previous_claims=annual_claims if case_type == "Market Rollover" else None,
                experience_premium=premium_before_gst if case_type == "Market Rollover" else None,
                previous_premium=previous_premium if case_type == "Market Rollover" else None,
                )


            with open("quote.pdf", "rb") as pdf:
                st.download_button(
                    "📄 Download Quote PDF",
                    data=pdf,
                    file_name="Meridian_Quote.pdf",
                    mime="application/pdf",
                    use_container_width=True,
                )

        except Exception as e:
            st.exception(e)