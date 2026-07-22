from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)
from reportlab.lib import colors
from reportlab.lib.units import inch
from reportlab.lib.styles import getSampleStyleSheet
from datetime import datetime


def create_quote_pdf(
    filename,
    case_type,
    company_name,
    member_count,
    construct,
    sum_insured,
    base_premium,
    net_premium,
    adjusted_premium,
    gst,
    final_premium,
    coverage_options,
    eligibility,
    ai_summary,
    pricing_method=None,
    previous_claims=None,
    experience_premium=None,
    previous_premium=None,
):
    styles = getSampleStyleSheet()
    styles["Heading2"].textColor = colors.HexColor("#1D4ED8")
    styles["Title"].textColor = colors.HexColor("#2563EB")

    doc = SimpleDocTemplate(filename,rightMargin=35,leftMargin=35,topMargin=35,bottomMargin=35,)

    story = []

    if case_type == "Renewal":
        title = "<b>Meridian Group Health Insurance Renewal Proposal</b>"
    else:
        title = "<b>Meridian Group Health Insurance Proposal</b>"

    story.append(Paragraph(title, styles["Title"]))

    story.append(Paragraph(f"Quote Date : {datetime.today().strftime('%d %b %Y')}", styles["Normal"]))
    
    story.append(Spacer(1, 15))
    story.append(Paragraph(f"Company Name : {company_name}", styles["Normal"]))
    story.append(Paragraph(f"Covered Lives : {member_count}", styles["Normal"]))
    story.append(Paragraph(f"Policy Construct : {construct}", styles["Normal"]))
    
    if sum_insured is None:
     story.append(Paragraph("Sum Insured : Member-wise (As per uploaded census data)",styles["Normal"]))
    else:
     story.append(Paragraph(f"Sum Insured : Rs. {sum_insured:,}", styles["Normal"]))

    story.append(Spacer(1, 15))

    story.append(Paragraph("<b>Premium Summary</b>", styles["Heading2"]))

    if case_type == "Market Rollover":

        premium_data = [
            ["Premium Component", "Amount"],
            ["Facility Premium", f"Rs. {adjusted_premium:,.0f}"],
            ["Previous Annual Premium", f"Rs. {previous_premium:,.0f}"],
            ["Previous Annual Claims", f"Rs. {previous_claims:,.0f}"],
            ["Pricing Method", pricing_method],
            ["Experience Premium", f"Rs. {experience_premium:,.0f}"],
            ["GST (18%)", f"Rs. {gst:,.0f}"],
            ["Final Premium", f"Rs. {final_premium:,.0f}"],
        ]

    else:

        premium_data = [
            ["Premium Component", "Amount"],
            ["Base Premium", f"Rs. {base_premium:,.0f}"],
            ["Net Premium", f"Rs. {net_premium:,.0f}"],
            ["After Minimum Floor", f"Rs. {adjusted_premium:,.0f}"],
            ["GST (18%)", f"Rs. {gst:,.0f}"],
            ["Total Premium", f"Rs. {final_premium:,.0f}"],
        ]

    table = Table(
        premium_data,
        colWidths=[250, 150]
    )

    table.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#2563EB")),
        ("TEXTCOLOR", (0,0), (-1,0), colors.white),
        ("GRID", (0,0), (-1,-1), 0.5, colors.grey),
        ("BACKGROUND", (0,1), (-1,-2), colors.whitesmoke),
        ("BACKGROUND", (0,-1), (-1,-1), colors.HexColor("#E8F5E9")),
        ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
        ("FONTNAME", (0,-1), (-1,-1), "Helvetica-Bold"),
        ("BOTTOMPADDING", (0,0), (-1,0), 8),
    ]))

    story.append(table)

    story.append(Spacer(1, 15))

    story.append(Paragraph("<b>Coverage Selected</b>", styles["Heading2"]))
    coverage_data = [["Benefit", "Selection"]]

    for key, value in coverage_options.items():
        coverage_data.append([key, value.replace("₹", "Rs.")])
    coverage_table = Table(coverage_data, colWidths=[220, 180])

    coverage_table.setStyle(TableStyle([
    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2563EB")),
    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
    ("BACKGROUND", (0, 1), (-1, -1), colors.whitesmoke),
    ("BOTTOMPADDING", (0, 0), (-1, 0), 8),
]))
    story.append(coverage_table)

    story.append(Spacer(1, 15))

    story.append(Paragraph("<b>Eligibility</b>", styles["Heading2"]))

    for item in eligibility:
        story.append(
            Paragraph("✓ " + item, styles["Normal"])
        )

    story.append(Spacer(1, 15))

    story.append(Paragraph("<b>AI Sales Insights</b>", styles["Heading2"]))

    for item in ai_summary["insights"]:
        story.append(
            Paragraph("✓ " + item, styles["Normal"])
        )

    story.append(Spacer(1, 10))

    story.append(Paragraph("<b>Recommended Actions</b>", styles["Heading2"]))

    for item in ai_summary["recommendations"]:
        story.append(
            Paragraph("✓  " + item, styles["Normal"])
        )
    
    story.append(Spacer(1,20))

    story.append(Paragraph("<b>Disclaimer</b>",styles["Heading2"]))
    story.append(Paragraph("This quotation is indicative and subject to Insurers underwriting guidelines, member eligibility, policy terms and conditions. Final premium is subject to underwriting approval.",styles["Normal"]))

    story.append(Spacer(1,20))

    story.append(
    Paragraph(
        "<font size=8 color='grey'>This quotation is indicative only and subject to Meridian underwriting guidelines.</font>",
        styles["Normal"],
    ))
    doc.build(story)