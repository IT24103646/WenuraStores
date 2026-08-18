import os
from typing import Any, Dict

from flask import current_app
from pymongo import ASCENDING, MongoClient


_mongo_client = None


def get_mongo_client() -> MongoClient:
    global _mongo_client
    if _mongo_client is None:
        uri = os.getenv("MONGO_URI")
        if not uri:
            raise RuntimeError("MONGO_URI is missing. Add it to your .env file before starting the app.")
        _mongo_client = MongoClient(uri, serverSelectionTimeoutMS=5000, retryWrites=True)
    return _mongo_client


def get_db() -> Any:
    uri = os.getenv("MONGO_URI")
    if not uri:
        raise RuntimeError("MONGO_URI is missing. Add it to your .env file before starting the app.")
    database_name = os.getenv("MONGO_DATABASE", "wenura_stores")
    client = get_mongo_client()
    return client[database_name]


def ping_database() -> Dict[str, Any]:
    client = get_mongo_client()
    result = client.admin.command("ping")
    return result


def create_indexes() -> None:
    db = get_db()
    db.users.create_index("username", unique=True)
    db.products.create_index("barcode", unique=True)
    db.products.create_index("product_name")
    db.products.create_index("category_id")
    db.customers.create_index("phone", unique=True)
    db.sales.create_index("bill_number", unique=True)
    db.sales.create_index("sale_datetime")
    db.sales.create_index("customer_id")
    db.stock_movements.create_index("product_id")
    db.stock_movements.create_index("created_at")
    db.purchases.create_index("purchase_date")
    db.expenses.create_index("expense_date")
    db.categories.create_index("name", unique=True)


def serialize_document(doc: Dict[str, Any] | None) -> Dict[str, Any] | None:
    if doc is None:
        return None
    result = dict(doc)
    for key, value in list(result.items()):
        if key == "_id":
            result["id"] = str(value)
            result["_id"] = str(value)
            result.pop("_id", None)
        if hasattr(value, "__class__") and value.__class__.__name__ == "ObjectId":
            result[key] = str(value)
    if "_id" in result:
        result["_id"] = str(result["_id"])
    if "id" not in result and "_id" in result:
        result["id"] = result["_id"]
    for alias in ["user_id", "product_id", "category_id", "customer_id", "supplier_id", "sale_id", "purchase_id"]:
        if "_id" in result and alias not in result:
            result[alias] = result["_id"]
    return result


def serialize_documents(rows):
    if not rows:
        return []
    return [serialize_document(row) for row in rows]
