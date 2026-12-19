from datetime import datetime, timezone
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer


def pdf_text(value):
    if isinstance(value, datetime):
        value = value.astimezone(timezone.utc).isoformat()
    return escape(str(value) if value is not None else "—").replace("\n", "<br/>")


def make_pdf(sections, from_date, to_date):
    output = BytesIO()
    document = SimpleDocTemplate(
        output,
        pagesize=A4,
        rightMargin=42,
        leftMargin=42,
        topMargin=54,
        bottomMargin=44,
        title="SVR CRM Report",
    )
    styles = getSampleStyleSheet()
    field = ParagraphStyle(
        "ReportField",
        parent=styles["BodyText"],
        fontSize=9,
        leading=13,
        spaceAfter=3,
        alignment=TA_LEFT,
    )
    record_style = ParagraphStyle(
        "Record",
        parent=styles["Heading3"],
        textColor=colors.HexColor("#153b54"),
        keepWithNext=True,
    )
    story = [
        Paragraph("SVR CRM Report", styles["Title"]),
        Paragraph(
            f"Reporting period: {from_date} to {to_date} (UTC)", styles["Normal"]
        ),
        Spacer(1, 12),
    ]
    for section_number, (title, headers, rows) in enumerate(sections):
        if section_number:
            story.append(PageBreak())
        story.append(
            Paragraph(f"{escape(title)} ({len(rows)} records)", styles["Heading1"])
        )
        if not rows:
            story.append(
                Paragraph("No records in the selected period.", styles["Normal"])
            )
        for row in rows:
            story.append(
                Paragraph(f"{escape(headers[0])} {pdf_text(row[0])}", record_style)
            )
            for label, value in zip(headers[1:], row[1:]):
                story.append(
                    Paragraph(f"<b>{escape(label)}:</b> {pdf_text(value)}", field)
                )
            story.append(Spacer(1, 8))

    def page_footer(canvas, doc):
        canvas.setFont("Helvetica", 9)
        canvas.setFillColor(colors.HexColor("#516273"))
        canvas.drawString(42, 24, "SVR CRM | Confidential report")
        canvas.drawRightString(A4[0] - 42, 24, f"Page {doc.page}")

    document.build(story, onFirstPage=page_footer, onLaterPages=page_footer)
    return output.getvalue()
