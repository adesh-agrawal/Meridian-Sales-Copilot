import pandas as pd


def calculate_icr(claims_df, premium):
    """
    Calculates Incurred Claims Ratio.
    """

    if claims_df is None or claims_df.empty:
        return None, None, None

    approved_col = None

    for col in claims_df.columns:
        if "Approved" in col:
            approved_col = col
            break

    if approved_col is None:
        return None, None, None

    total_claims = claims_df[approved_col].fillna(0).sum()

    icr = (total_claims / premium) * 100

    if icr < 60:
        loading = -20

    elif icr < 80:
        loading = -10

    elif icr < 100:
        loading = 0

    elif icr < 125:
        loading = 12

    elif icr < 150:
        loading = 25

    else:
        loading = "REFER"

    return total_claims, icr, loading

# ----------------------------
# Market Rollover Pricing
# ----------------------------

def calculate_market_rollover(
    annual_claims,
    previous_premium,
    member_count,
    rack_rate_premium,
):

    # Cost Plus Premium
    experience_premium = (
        annual_claims
        * 1.04      # IBNR
        * 1.07      # Inflation
        * 1.03      # Admin
        * 1.08      # Brokerage
    )

    previous_rate = previous_premium / member_count
    experience_rate = experience_premium / member_count

    minimum_allowed_rate = previous_rate * 0.80

    if experience_rate < minimum_allowed_rate:
        final_premium = rack_rate_premium
        pricing_method = "Facility Rack Rate"
    else:
        final_premium = experience_premium
        pricing_method = "Experience Pricing"

    return final_premium, pricing_method