from typing import Any, Dict


def calculate_discount_breakdown(subtotal: float, product: Dict[str, Any], category: Dict[str, Any] | None, customer: Dict[str, Any] | None):
    if subtotal is None:
        subtotal = 0.0

    product_discount_rate = float(product.get("product_discount") or 0)
    category_discount_rate = float((category or {}).get("discount_percent") or 0)
    customer_discount_rate = float((customer or {}).get("special_discount") or 0)

    primary_discount_rate = max(product_discount_rate, category_discount_rate)
    primary_discount = subtotal * (primary_discount_rate / 100)
    discounted_subtotal = subtotal - primary_discount
    customer_discount = discounted_subtotal * (customer_discount_rate / 100)
    final_discount = primary_discount + customer_discount
    total = subtotal - final_discount

    return {
        "subtotal": round(float(subtotal), 2),
        "primary_discount_rate": round(primary_discount_rate, 2),
        "primary_discount": round(float(primary_discount), 2),
        "customer_discount_rate": round(customer_discount_rate, 2),
        "customer_discount": round(float(customer_discount), 2),
        "discount": round(float(final_discount), 2),
        "total": round(float(total), 2),
    }


def get_effective_discount_rates(product: Dict[str, Any], category: Dict[str, Any] | None):
    product_discount_rate = float(product.get("product_discount") or 0)
    category_discount_rate = float((category or {}).get("discount_percent") or 0)
    return {
        "product_discount_rate": round(product_discount_rate, 2),
        "category_discount_rate": round(category_discount_rate, 2),
        "effective_rate": round(max(product_discount_rate, category_discount_rate), 2),
    }
