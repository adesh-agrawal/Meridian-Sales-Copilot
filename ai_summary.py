def generate_ai_summary(
    member_count,
    construct,
    sum_insured,
    base_premium,
    net_premium,
    final_premium,
    coverage_options,
):
    """
    Generates simple rule-based AI insights.
    (Can later be replaced by GPT with same function signature.)
    """

    insights = []

    # -----------------------------------------
    # Premium Movement
    # -----------------------------------------

    increase = net_premium - base_premium

    if increase > 0:
        insights.append(
            f"Premium increased by ₹{increase:,.0f} due to selected coverage enhancements."
        )
    else:
        insights.append(
            "Coverage selections did not increase the premium over the base rate."
        )

    # -----------------------------------------
    # Lives
    # -----------------------------------------

    if member_count < 15:
        insights.append(
            "This group has fewer than 15 lives. It may require insurer approval."
        )
    else:
        insights.append(
            "Group size satisfies the standard Insurer facility requirement."
        )

    # -----------------------------------------
    # Room Rent
    # -----------------------------------------

    room = coverage_options.get("Room Rent", "")

    if "No capping" in room:
        insights.append(
            "No room rent cap provides broader hospitalization coverage but increases premium."
        )

    # -----------------------------------------
    # Co-pay
    # -----------------------------------------

    copay = coverage_options.get("Co-pay", "")

    if "Nil" in copay:
        insights.append(
            "Nil co-pay provides the richest coverage but results in a higher premium."
        )

    elif "20%" in copay:
        insights.append(
            "20% co-pay significantly reduces premium but increases employee out-of-pocket expenses."
        )

    # -----------------------------------------
    # Maternity
    # -----------------------------------------

    maternity = coverage_options.get("Maternity", "")

    if "Enhanced" in maternity:
        insights.append(
            "Enhanced maternity benefit contributes to premium increase."
        )

    elif "Excluded" in maternity:
        insights.append(
            "Excluding maternity helps reduce premium."
        )

    # -----------------------------------------
    # OPD
    # -----------------------------------------

    opd = coverage_options.get("OPD", "")

    if opd != "No OPD":
        insights.append(
            f"OPD cover ({opd}) increases annual premium but improves outpatient coverage."
        )

    # -----------------------------------------
    # Recommendation
    # -----------------------------------------

    recommendations = []

    if "No capping" in room:
        recommendations.append("Consider room rent capping to reduce premium.")

    if "Nil" in copay:
        recommendations.append("A 10% co-pay can reduce premium.")

    if "Included" in maternity:
        recommendations.append("If maternity benefit is not required, excluding it reduces cost.")

    if opd != "No OPD":
        recommendations.append("Removing OPD cover lowers premium.")

    return {
        "insights": insights,
        "recommendations": recommendations,
    }