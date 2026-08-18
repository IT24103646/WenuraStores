from datetime import datetime


def generate_bill_number():
    return f"INV-{datetime.now().strftime('%Y%m%d')}-{datetime.now().strftime('%H%M%S')}"
