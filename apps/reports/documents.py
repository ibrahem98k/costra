from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from django.http import FileResponse
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from apps.core.listing import iqd


@dataclass(frozen=True)
class Document:
    title: str
    notes: tuple
    headers: tuple
    rows: tuple


def amount(minor):
    return Decimal(minor) / 100


def display(value):
    if isinstance(value, Decimal):
        return iqd(int(value * 100))
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def xlsx_file(document, filename):
    stream = BytesIO()
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "COSTRA"
    sheet.append([document.title])
    for note in document.notes:
        sheet.append([note])
    sheet.append(document.headers)
    header_row = sheet.max_row
    for row in document.rows:
        sheet.append(row)
    for row in sheet.iter_rows():
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = "s"
            if isinstance(cell.value, Decimal):
                cell.number_format = '#,##0.00 "IQD"'
            if cell.row == header_row:
                cell.fill = PatternFill("solid", fgColor="1E293B")
                cell.font = Font(color="FFFFFF", bold=True)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    for index, header in enumerate(document.headers, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = max(20, min(42, len(header) + 8))
    sheet.freeze_panes = f"A{header_row + 1}"
    workbook.save(stream)
    stream.seek(0)
    return FileResponse(
        stream, as_attachment=True, filename=f"{filename}.xlsx",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


def pdf_file(document, filename):
    stream = BytesIO()
    pagesize = A4 if len(document.headers) <= 4 else landscape(A4)
    pdf = SimpleDocTemplate(stream, pagesize=pagesize, leftMargin=28, rightMargin=28,
                            topMargin=30, bottomMargin=34, title=document.title, author="COSTRA")
    styles = getSampleStyleSheet()
    styles["BodyText"].fontSize = 9
    styles["BodyText"].leading = 12
    styles["BodyText"].splitLongWords = True

    def paragraph(text, style="BodyText"):
        return Paragraph(escape(display(text)).replace("\n", "<br/>"), styles[style])

    elements = [paragraph(document.title, "Title")]
    elements.extend(paragraph(note) for note in document.notes)
    data = [[paragraph(name) for name in document.headers]]
    data.extend([paragraph(value) for value in row] for row in document.rows)
    table = LongTable(data, colWidths=[pdf.width / len(document.headers)] * len(document.headers), repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.HexColor("#64748B")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    elements.extend([Spacer(1, 10), table])

    def footer(canvas, layout):
        canvas.setFont("Helvetica", 8)
        canvas.drawString(28, 20, "COSTRA")
        canvas.drawRightString(pagesize[0] - 28, 20, f"Page {layout.page}")

    pdf.build(elements, onFirstPage=footer, onLaterPages=footer)
    stream.seek(0)
    return FileResponse(stream, as_attachment=True, filename=f"{filename}.pdf", content_type="application/pdf")
