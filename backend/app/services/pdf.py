"""Resume PDF rendering with ReportLab (FR-12).

The PDF is built *only* from validated bullets and confirmed facts —
callers pass finished section items, never raw profile/job text mixes.
"""

from __future__ import annotations

import io
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


def _safe(text: str) -> str:
    # Standard Helvetica fonts are WinAnsi; keep odd glyphs from breaking builds.
    cleaned = text.encode("cp1252", errors="replace").decode("cp1252")
    return escape(" ".join(cleaned.split()))


def build_resume_pdf(
    *,
    display_name: str,
    target: str,
    sections: list[tuple[str, list[str]]],
    footer_note: str,
) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=LETTER,
        leftMargin=0.8 * inch,
        rightMargin=0.8 * inch,
        topMargin=0.8 * inch,
        bottomMargin=0.8 * inch,
        title=f"Resume - {display_name}",
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("Title2", parent=styles["Title"], fontSize=22, spaceAfter=2)
    target_style = ParagraphStyle("Target", parent=styles["Normal"], fontSize=11, textColor="#444444", spaceAfter=10)
    heading_style = ParagraphStyle(
        "Section", parent=styles["Heading2"], fontSize=13, spaceBefore=12, spaceAfter=4,
        borderPadding=(0, 0, 2, 0),
    )
    body_style = ParagraphStyle("Body2", parent=styles["Normal"], fontSize=10.5, leading=14, spaceAfter=3)
    footer_style = ParagraphStyle("Footer", parent=styles["Normal"], fontSize=8, textColor="#666666", spaceBefore=16)

    story = [
        Paragraph(_safe(display_name), title_style),
        Paragraph(_safe(target), target_style),
    ]
    for heading, items in sections:
        if not items:
            continue
        story.append(Paragraph(_safe(heading), heading_style))
        for item in items:
            story.append(Paragraph(_safe(item), body_style))
    story.append(Spacer(1, 8))
    story.append(Paragraph(_safe(footer_note), footer_style))
    doc.build(story)
    return buffer.getvalue()
