import io

from bson import ObjectId
from flask import abort
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from database import get_db


def generate_receipt_pdf(sale_id):
    db = get_db()
    sale = db.sales.find_one({"_id": ObjectId(sale_id)})
    if not sale:
        abort(404)

    customer = db.customers.find_one({"_id": sale.get("customer_id")}) if sale.get("customer_id") else None
    cashier = db.users.find_one({"_id": sale.get("cashier_id")}) if sale.get("cashier_id") else None

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4)
    styles = getSampleStyleSheet()
    story = []

    story.append(Paragraph("WENURA STORES", styles['Title']))
    story.append(Paragraph("Address: 123 Main Street, Colombo 03", styles['Normal']))
    story.append(Paragraph("Phone: +94 11 234 5678", styles['Normal']))
    story.append(Spacer(1, 12))
    story.append(Paragraph(f"Bill Number: {sale.get('bill_number')}", styles['Normal']))
    sale_date = sale.get('sale_datetime')
    story.append(Paragraph(f"Date: {sale_date.strftime('%Y-%m-%d') if hasattr(sale_date, 'strftime') else sale_date}", styles['Normal']))
    story.append(Paragraph(f"Time: {sale_date.strftime('%H:%M:%S') if hasattr(sale_date, 'strftime') else sale_date}", styles['Normal']))
    story.append(Paragraph(f"Cashier: {cashier.get('full_name') if cashier else 'Unknown'}", styles['Normal']))
    story.append(Paragraph(f"Customer: {customer.get('name') if customer else 'Walk-in Customer'}", styles['Normal']))
    story.append(Spacer(1, 12))

    table_data = [["Product", "Qty", "Price", "Discount", "Total"]]
    for item in sale.get("items", []):
        table_data.append([
            item.get('product_name', 'Item'),
            str(item.get('quantity', 0)),
            f"Rs. {float(item.get('unit_price', 0)):.2f}",
            f"Rs. {float(item.get('discount_amount', 0)):.2f}",
            f"Rs. {float(item.get('line_total', 0)):.2f}",
        ])

    table = Table(table_data, colWidths=[180, 40, 70, 70, 80])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#1d3557')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -1), 1, colors.grey),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('ALIGN', (1, 1), (-1, -1), 'CENTER'),
    ]))
    story.append(table)
    story.append(Spacer(1, 12))
    story.append(Paragraph(f"Subtotal: Rs. {float(sale.get('subtotal', 0)):.2f}", styles['Normal']))
    story.append(Paragraph(f"Discount: Rs. {float(sale.get('discount_amount', 0)):.2f}", styles['Normal']))
    story.append(Paragraph(f"Total: Rs. {float(sale.get('total', 0)):.2f}", styles['Normal']))
    story.append(Paragraph(f"Cash Received: Rs. {float(sale.get('cash_received', 0)):.2f}", styles['Normal']))
    story.append(Paragraph(f"Change: Rs. {float(sale.get('change_amount', 0)):.2f}", styles['Normal']))
    story.append(Spacer(1, 20))
    story.append(Paragraph("THANK YOU!", styles['Title']))
    story.append(Paragraph("COME AGAIN!", styles['Title']))

    doc.build(story)
    buffer.seek(0)
    return buffer
