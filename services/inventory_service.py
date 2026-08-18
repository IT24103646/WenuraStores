from datetime import datetime

from bson import ObjectId

from database import get_db


def get_low_stock_products(limit=10):
    db = get_db()
    return list(db.products.find({"active": True, "$expr": {"$lte": ["$current_stock", "$minimum_stock_level"]}}).sort("current_stock", 1).limit(limit))


def create_stock_movement(product_id, quantity, movement_type, user_id, notes=None, sale_id=None, purchase_id=None):
    db = get_db()
    db.stock_movements.insert_one({
        "product_id": ObjectId(product_id) if not isinstance(product_id, ObjectId) else product_id,
        "quantity": quantity,
        "movement_type": movement_type,
        "user_id": ObjectId(user_id) if not isinstance(user_id, ObjectId) else user_id,
        "sale_id": ObjectId(sale_id) if sale_id and not isinstance(sale_id, ObjectId) else sale_id,
        "purchase_id": ObjectId(purchase_id) if purchase_id and not isinstance(purchase_id, ObjectId) else purchase_id,
        "notes": notes or "",
        "created_at": datetime.utcnow(),
    })
    return True
