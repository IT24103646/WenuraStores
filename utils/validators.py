from decimal import Decimal


ALLOWED_UNITS = {"piece", "packet", "bottle", "box", "kg", "g", "litre", "ml"}


def is_valid_number(value):
    try:
        return Decimal(str(value)) >= 0
    except Exception:
        return False


def validate_product_payload(data):
    if not data.get("product_name") or not str(data.get("product_name")).strip():
        return "Product name is required."
    if not data.get("barcode") or not str(data.get("barcode")).strip():
        return "Barcode is required."
    if not data.get("category_id"):
        return "Category is required."
    if not data.get("unit") or str(data.get("unit")).strip() not in ALLOWED_UNITS:
        return "Please select a valid unit."
    if not is_valid_number(data.get("buying_price", 0)):
        return "Buying price cannot be negative."
    if not is_valid_number(data.get("selling_price", 0)):
        return "Selling price cannot be negative."
    if not is_valid_number(data.get("current_stock", 0)):
        return "Stock cannot be negative."
    if not is_valid_number(data.get("minimum_stock_level", 0)):
        return "Minimum stock level cannot be negative."
    discount_value = float(data.get("product_discount") or 0)
    if discount_value < 0 or discount_value > 100:
        return "Discount must be between 0 and 100."
    return None


def validate_customer_payload(data):
    if not data.get("name") or not str(data.get("name")).strip():
        return "Customer name is required."
    if not data.get("phone") or not str(data.get("phone")).strip():
        return "Customer phone is required."
    discount_value = float(data.get("special_discount") or 0)
    if discount_value < 0 or discount_value > 100:
        return "Customer discount must be between 0 and 100."
    return None


def validate_expense_payload(data):
    if not data.get("category") or not str(data.get("category")).strip():
        return "Expense category is required."
    try:
        amount = float(data.get("amount") or 0)
    except ValueError:
        return "Amount must be a valid number."
    if amount <= 0:
        return "Expense amount must be greater than zero."
    if not data.get("expense_date"):
        return "Expense date is required."
    return None


def validate_stock_adjustment_payload(data):
    if not data.get("product_id"):
        return "Product is required."
    try:
        quantity = int(data.get("quantity") or 0)
    except ValueError:
        return "Quantity must be a number."
    if quantity == 0:
        return "Quantity cannot be zero."
    if not data.get("reason") or not str(data.get("reason")).strip():
        return "Adjustment reason is required."
    return None
