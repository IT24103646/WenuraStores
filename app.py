import io
import json
import os
import cloudinary
from datetime import datetime
from decimal import Decimal, InvalidOperation

from bson import ObjectId
from flask import Flask, abort, jsonify, redirect, render_template, request, send_file, session, url_for
from pymongo.errors import DuplicateKeyError, PyMongoError
from werkzeug.security import check_password_hash, generate_password_hash

from config import Config
from database import create_indexes, get_db, ping_database

try:
    from services.discount_service import calculate_discount_breakdown
except Exception:  # pragma: no cover
    calculate_discount_breakdown = None

try:
    from utils.validators import (
        validate_customer_payload,
        validate_expense_payload,
        validate_product_payload,
        validate_stock_adjustment_payload,
    )
except Exception:  # pragma: no cover
    validate_customer_payload = validate_expense_payload = validate_product_payload = validate_stock_adjustment_payload = lambda *args, **kwargs: None


app = Flask(__name__)
app.config.from_object(Config)
app.secret_key = app.config["SECRET_KEY"]

cloudinary.config(
    cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
    api_key=os.getenv("CLOUDINARY_API_KEY"),
    api_secret=os.getenv("CLOUDINARY_API_SECRET")
)

def current_user():
    return session.get("user")


def serialize_document(doc):
    if doc is None:
        return None
    result = dict(doc)
    for key, value in list(result.items()):
        if isinstance(value, ObjectId):
            result[key] = str(value)
    if "_id" in result:
        result["_id"] = str(result["_id"])
        result["id"] = result["_id"]
    if "user_id" in result and not isinstance(result["user_id"], str):
        result["user_id"] = str(result["user_id"])
    if "customer_id" in result and not isinstance(result["customer_id"], str):
        result["customer_id"] = str(result["customer_id"])
    if "category_id" in result and not isinstance(result["category_id"], str):
        result["category_id"] = str(result["category_id"])
    if "product_id" in result and not isinstance(result["product_id"], str):
        result["product_id"] = str(result["product_id"])
    return result


def serialize_documents(docs):
    return [serialize_document(doc) for doc in docs]


def to_decimal(value):
    try:
        return Decimal(str(value or 0))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")


def money(value):
    return float(Decimal(str(value or 0)).quantize(Decimal("0.01")))


def ensure_db():
    if not Config.MONGO_URI:
        raise RuntimeError("MONGO_URI is missing. Add it to the .env file before starting the app.")
    try:
        ping_database()
    except Exception as exc:
        raise RuntimeError(f"MongoDB connection failed: {exc}") from exc


def get_collection(name):
    ensure_db()
    return get_db()[name]


def login_required(view_func):
    def wrapper(*args, **kwargs):
        if not session.get("user"):
            return redirect(url_for("login_page"))
        return view_func(*args, **kwargs)

    wrapper.__name__ = view_func.__name__
    return wrapper


def role_required(*roles):
    def decorator(view_func):
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user or user.get("role") not in roles:
                return redirect(url_for("dashboard"))
            return view_func(*args, **kwargs)

        wrapper.__name__ = view_func.__name__
        return wrapper

    return decorator


@app.context_processor
def inject_user():
    return {"user": current_user()}


@app.errorhandler(RuntimeError)
def handle_runtime_error(error):
    if request.path.startswith("/api/"):
        return jsonify({"ok": False, "message": str(error)}), 500
    return render_template("login.html", error=str(error))


@app.route("/health")
def health_check():
    try:
        data = ping_database()
        return jsonify({"status": "ok", "database": "mongodb", "pong": data.get("ok")})
    except Exception as exc:
        return jsonify({"status": "error", "database": "mongodb", "message": str(exc)}), 500


@app.route("/")
def index():
    return redirect(url_for("login_page"))


@app.route("/login", methods=["GET", "POST"])
def login_page():
    error = None
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        try:
            user = get_collection("users").find_one({"username": username, "active": True})
            if user is None or not check_password_hash(user.get("password_hash", ""), password):
                error = "Invalid username or password."
            else:
                session["user"] = {
                    "user_id": str(user["_id"]),
                    "username": user["username"],
                    "full_name": user.get("full_name", user["username"]),
                    "role": user.get("role", "CASHIER"),
                }
                return redirect(url_for("dashboard"))
        except Exception as exc:
            error = str(exc)
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login_page"))


@app.route("/dashboard")
@login_required
def dashboard():
    db = get_db()
    users_count = db.users.count_documents({})
    products_count = db.products.count_documents({"active": True})
    sales_count = db.sales.count_documents({})
    today = datetime.utcnow().strftime("%Y-%m-%d")
    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    today_sales = sum((sale.get("total") or 0) for sale in db.sales.find({"sale_datetime": {"$gte": today_start}}))
    today_bills = db.sales.count_documents({"sale_datetime": {"$gte": today_start}})
    today_profit = sum((sale.get("total") or 0) for sale in db.sales.find({"sale_datetime": {"$gte": today_start}})) * 0.2
    low_stock = db.products.count_documents({"active": True, "$expr": {"$lte": ["$current_stock", "$minimum_stock_level"]}})
    monthly_sales = list(db.sales.aggregate([
        {"$match": {"sale_datetime": {"$gte": datetime.utcnow().replace(month=1, day=1, hour=0, minute=0, second=0, microsecond=0)}}},
        {"$group": {"_id": {"$dateToString": {"format": "%Y-%m", "date": "$sale_datetime"}}, "total_sales": {"$sum": "$total"}}},
        {"$sort": {"_id": 1}}
    ]))
    recent_sales = list(db.sales.find({}).sort("sale_datetime", -1).limit(6))
    best_sellers = []
    for sale in recent_sales:
        for item in sale.get("items", []):
            best_sellers.append({"product_name": item.get("product_name"), "total_qty": item.get("quantity", 0), "total_revenue": item.get("line_total", 0)})
    low_stock_products = list(db.products.find({"active": True, "$expr": {"$lte": ["$current_stock", "$minimum_stock_level"]}}).limit(10))
    metrics = {
        "today_sales": round(today_sales, 2),
        "today_bills": today_bills,
        "today_profit": round(today_profit, 2),
        "low_stock": low_stock,
        "total_products": products_count,
        "registered_customers": db.customers.count_documents({}),
    }
    return render_template(
        "dashboard.html",
        metrics=metrics,
        low_stock_products=serialize_documents(low_stock_products),
        recent_sales=serialize_documents(recent_sales),
        best_sellers=best_sellers,
        monthly_sales=[{"month": item["_id"], "total_sales": item["total_sales"]} for item in monthly_sales],
    )


@app.route("/products")
@login_required
def products_page():
    categories = list(get_collection("categories").find({"active": True}))
    return render_template("products.html", categories=serialize_documents(categories))


@app.route("/customers")
@login_required
def customers_page():
    return render_template("customers.html")


@app.route("/pos")
@login_required
def pos_page():
    categories = list(get_collection("categories").find({"active": True}))
    customers = list(get_collection("customers").find({}))
    return render_template("pos.html", categories=serialize_documents(categories), customers=serialize_documents(customers))


@app.route("/inventory")
@login_required
def inventory_page():
    return render_template("inventory.html")


@app.route("/purchases")
@login_required
def purchases_page():
    suppliers = list(get_collection("suppliers").find({}))
    products = list(get_collection("products").find({"active": True}))
    return render_template("purchases.html", suppliers=serialize_documents(suppliers), products=serialize_documents(products))


@app.route("/sales")
@login_required
def sales_page():
    return render_template("sales.html")


@app.route("/reports")
@login_required
def reports_page():
    return render_template("reports.html")


@app.route("/expenses")
@login_required
def expenses_page():
    return render_template("expenses.html")


@app.route("/users")
@login_required
def users_page():
    return render_template("users.html")


@app.route("/receipt/<sale_id>")
@login_required
def receipt_page(sale_id):
    sale = get_collection("sales").find_one({"_id": ObjectId(sale_id)})
    if not sale:
        abort(404)
    return render_template("receipt.html", sale=serialize_document(sale))


@app.route("/api/categories", methods=["GET", "POST", "PUT"])
@login_required
def categories_api():
    collection = get_collection("categories")
    if request.method == "GET":
        q = (request.args.get("q") or "").strip().lower()
        query = {"active": True}
        if q:
            query["name"] = {"$regex": q, "$options": "i"}
        return jsonify(serialize_documents(list(collection.find(query))))
    payload = request.get_json(silent=True) or {}
    name = (payload.get("name") or "").strip()
    if not name:
        return jsonify({"ok": False, "message": "Category name is required."}), 400
    discount = float(payload.get("discount_percent") or 0)
    if discount < 0 or discount > 100:
        return jsonify({"ok": False, "message": "Discount must be between 0 and 100."}), 400
    if request.method == "POST":
        if collection.find_one({"name": {"$regex": f"^{name}$", "$options": "i"}}):
            return jsonify({"ok": False, "message": "Category already exists."}), 400
        item = {"name": name, "discount_percent": discount, "active": True, "created_at": datetime.utcnow(), "updated_at": datetime.utcnow()}
        result = collection.insert_one(item)
        return jsonify({"ok": True, "message": "Category created.", "category_id": str(result.inserted_id)})
    category_id = payload.get("category_id")
    if not category_id:
        return jsonify({"ok": False, "message": "Category id is required."}), 400
    collection.update_one({"_id": ObjectId(category_id)}, {"$set": {"name": name, "discount_percent": discount, "updated_at": datetime.utcnow()}})
    return jsonify({"ok": True, "message": "Category updated."})


@app.route("/api/products", methods=["GET", "POST", "PUT"])
@login_required
def products_api():
    collection = get_collection("products")
    if request.method == "GET":
        q = (request.args.get("q") or "").strip()
        category_id = request.args.get("category_id")
        query = {"active": True}
        if category_id:
            try:
                query["category_id"] = ObjectId(category_id)
            except Exception:
                query["category_id"] = category_id
        if q:
            query["$or"] = [
                {"product_name": {"$regex": q, "$options": "i"}},
                {"barcode": {"$regex": q, "$options": "i"}},
            ]
        items = list(collection.find(query))
        rows = []
        for item in items:
            row = serialize_document(item)
            category = get_collection("categories").find_one({"_id": item.get("category_id")})
            row["category_name"] = category.get("name") if category else "Uncategorized"
            row["category_id"] = str(item.get("category_id")) if item.get("category_id") else None
            row["product_id"] = str(item.get("_id"))
            rows.append(row)
        return jsonify(rows)

    payload = request.get_json(silent=True) or {}
    validation_error = validate_product_payload(payload)
    if validation_error:
        return jsonify({"ok": False, "message": validation_error}), 400
    barcode = str(payload.get("barcode") or "").strip()
    if collection.find_one({"barcode": barcode, "active": True}) and not payload.get("product_id"):
        return jsonify({"ok": False, "message": "Barcode already exists."}), 400
    category_id = payload.get("category_id")
    try:
        category_object_id = ObjectId(category_id)
    except Exception:
        return jsonify({"ok": False, "message": "Invalid category."}), 400
    data = {
        "product_name": str(payload["product_name"]).strip(),
        "barcode": barcode,
        "category_id": category_object_id,
        "buying_price": float(payload.get("buying_price") or 0),
        "selling_price": float(payload.get("selling_price") or 0),
        "current_stock": int(payload.get("current_stock") or 0),
        "minimum_stock_level": int(payload.get("minimum_stock_level") or 0),
        "unit": str(payload.get("unit") or "piece").strip(),
        "product_discount": float(payload.get("product_discount") or 0),
        "expiry_date": payload.get("expiry_date") or None,
        "active": True,
    }
    if request.method == "POST":
        data["created_at"] = datetime.utcnow()
        data["updated_at"] = datetime.utcnow()
        inserted = collection.insert_one(data)
        return jsonify({"ok": True, "message": "Product created.", "product_id": str(inserted.inserted_id)})
    product_id = payload.get("product_id")
    if not product_id:
        return jsonify({"ok": False, "message": "Product id is required."}), 400
    collection.update_one({"_id": ObjectId(product_id)}, {"$set": {**data, "updated_at": datetime.utcnow()}})
    return jsonify({"ok": True, "message": "Product updated."})


@app.route("/api/products/<product_id>", methods=["GET", "DELETE"])
@login_required
def product_detail(product_id):
    collection = get_collection("products")
    try:
        item = collection.find_one({"_id": ObjectId(product_id)})
    except Exception:
        return jsonify({"ok": False, "message": "Invalid product id."}), 400
    if not item:
        return jsonify({"ok": False, "message": "Product not found."}), 404
    if request.method == "DELETE":
        collection.update_one({"_id": item["_id"]}, {"$set": {"active": False, "updated_at": datetime.utcnow()}})
        return jsonify({"ok": True, "message": "Product deactivated."})
    row = serialize_document(item)
    row["product_id"] = str(item["_id"])
    row["category_id"] = str(item.get("category_id")) if item.get("category_id") else None
    return jsonify(row)


@app.route("/api/customers", methods=["GET", "POST", "PUT"])
@login_required
def customers_api():
    collection = get_collection("customers")
    if request.method == "GET":
        q = (request.args.get("q") or "").strip()
        query = {}
        if q:
            query["$or"] = [{"name": {"$regex": q, "$options": "i"}}, {"phone": {"$regex": q, "$options": "i"}}]
        rows = []
        for item in collection.find(query):
            row = serialize_document(item)
            row["customer_id"] = str(item["_id"])
            rows.append(row)
        return jsonify(rows)
    payload = request.get_json(silent=True) or {}
    validation_error = validate_customer_payload(payload)
    if validation_error:
        return jsonify({"ok": False, "message": validation_error}), 400
    name = str(payload.get("name") or "").strip()
    phone = str(payload.get("phone") or "").strip()
    if request.method == "POST":
        if collection.find_one({"phone": phone}):
            return jsonify({"ok": False, "message": "Customer phone already exists."}), 400
        inserted = collection.insert_one({
            "name": name,
            "phone": phone,
            "special_discount": float(payload.get("special_discount") or 0),
            "total_purchases": 0.0,
            "purchase_count": 0,
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow(),
        })
        return jsonify({"ok": True, "message": "Customer created.", "customer_id": str(inserted.inserted_id)})
    customer_id = payload.get("customer_id")
    if not customer_id:
        return jsonify({"ok": False, "message": "Customer id is required."}), 400
    collection.update_one({"_id": ObjectId(customer_id)}, {"$set": {"name": name, "phone": phone, "special_discount": float(payload.get("special_discount") or 0), "updated_at": datetime.utcnow()}})
    return jsonify({"ok": True, "message": "Customer updated."})


@app.route("/api/pos/search")
@login_required
def pos_search():
    term = (request.args.get("q") or "").strip()
    query = {"active": True}
    if term:
        query["$or"] = [
            {"product_name": {"$regex": term, "$options": "i"}},
            {"barcode": {"$regex": term, "$options": "i"}},
            {"category_id": {"$in": [ObjectId(x["_id"]) for x in get_collection("categories").find({"name": {"$regex": term, "$options": "i"}})]} if term else ""}
        ]
    rows = []
    for product in get_collection("products").find(query):
        row = serialize_document(product)
        row["product_id"] = str(product["_id"])
        category = get_collection("categories").find_one({"_id": product.get("category_id")})
        row["category_name"] = category.get("name") if category else ""
        row["category_discount"] = float((category or {}).get("discount_percent") or 0)
        row["discount_percent"] = float((category or {}).get("discount_percent") or 0)
        rows.append(row)
    return jsonify(rows)


@app.route("/api/pos/checkout", methods=["POST"])
@login_required
def pos_checkout():
    payload = request.get_json(silent=True) or {}
    items = payload.get("items") or []
    if not items:
        return jsonify({"ok": False, "message": "Cart is empty."}), 400
    customer_id = payload.get("customer_id")
    cash_received = float(payload.get("cash_received") or 0)
    customer = None
    if customer_id:
        try:
            customer = get_collection("customers").find_one({"_id": ObjectId(customer_id)})
        except Exception:
            return jsonify({"ok": False, "message": "Invalid customer."}), 400
    subtotal = Decimal("0")
    sale_items = []
    for item in items:
        product = get_collection("products").find_one({"_id": ObjectId(item["product_id"])})
        if not product or not product.get("active"):
            return jsonify({"ok": False, "message": "Product not found."}), 400
        quantity = int(item.get("quantity") or 0)
        if quantity <= 0:
            return jsonify({"ok": False, "message": "Invalid quantity."}), 400
        if product.get("current_stock", 0) < quantity:
            return jsonify({"ok": False, "message": f"Insufficient stock for {product['product_name']}"}), 400
        product_discount = float(product.get("product_discount") or 0)
        category = get_collection("categories").find_one({"_id": product.get("category_id")}) if product.get("category_id") else None
        category_discount = float((category or {}).get("discount_percent") or 0)
        customer_discount = float((customer or {}).get("special_discount") or 0)
        breakdown = calculate_discount_breakdown(item["selling_price"], {"product_discount": product_discount}, category, customer)
        line_total = Decimal(str(breakdown["final_total"])) if breakdown else Decimal(str(item["selling_price"])) * Decimal(quantity)
        unit_price = Decimal(str(item["selling_price"]))
        subtotal += unit_price * Decimal(quantity)
        sale_items.append({
            "product_id": product["_id"],
            "product_name": product["product_name"],
            "quantity": quantity,
            "unit_price": float(unit_price),
            "discount_amount": round(float(Decimal(str(item["selling_price"])) * Decimal(quantity) - line_total), 2),
            "line_total": float(line_total),
        })
    breakdown = calculate_discount_breakdown(float(subtotal), {"product_discount": 0}, None, customer)
    total_discount = Decimal(str(breakdown.get("discount", 0))) if breakdown else Decimal("0")
    final_total = Decimal(str(subtotal)) - total_discount
    if cash_received < float(final_total):
        return jsonify({"ok": False, "message": "Cash received is less than total."}), 400
    bill_number = f"INV-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}-{len(list(get_collection('sales').find({})))}"
    user = current_user()
    sale_doc = {
        "bill_number": bill_number,
        "customer_id": ObjectId(customer_id) if customer_id else None,
        "cashier_id": ObjectId(user["user_id"]),
        "items": sale_items,
        "subtotal": float(subtotal),
        "discount_amount": float(total_discount),
        "total": float(final_total),
        "cash_received": float(cash_received),
        "change_amount": float(cash_received - final_total),
        "payment_method": "CASH",
        "sale_datetime": datetime.utcnow(),
    }
    sale_id = get_collection("sales").insert_one(sale_doc).inserted_id
    for item in items:
        product_id = ObjectId(item["product_id"])
        quantity = int(item.get("quantity") or 0)
        product = get_collection("products").find_one({"_id": product_id})
        get_collection("products").update_one({"_id": product_id}, {"$inc": {"current_stock": -quantity}, "$set": {"updated_at": datetime.utcnow()}})
        get_collection("stock_movements").insert_one({
            "product_id": product_id,
            "quantity": -quantity,
            "movement_type": "SALE",
            "user_id": ObjectId(user["user_id"]),
            "sale_id": sale_id,
            "notes": "Sale completed",
            "created_at": datetime.utcnow(),
        })
    if customer:
        get_collection("customers").update_one({"_id": customer["_id"]}, {"$inc": {"total_purchases": float(final_total), "purchase_count": 1}, "$set": {"updated_at": datetime.utcnow()}})
    return jsonify({"ok": True, "message": "Sale completed.", "bill_number": bill_number, "sale_id": str(sale_id)})


@app.route("/api/stock-adjustment", methods=["POST"])
@login_required
def stock_adjustment():
    payload = request.get_json(silent=True) or {}
    validation_error = validate_stock_adjustment_payload(payload)
    if validation_error:
        return jsonify({"ok": False, "message": validation_error}), 400
    product = get_collection("products").find_one({"_id": ObjectId(payload["product_id"])})
    if not product:
        return jsonify({"ok": False, "message": "Product not found."}), 404
    quantity = int(payload.get("quantity") or 0)
    if product.get("current_stock", 0) + quantity < 0:
        return jsonify({"ok": False, "message": "Stock cannot go negative."}), 400
    get_collection("products").update_one({"_id": product["_id"]}, {"$inc": {"current_stock": quantity}, "$set": {"updated_at": datetime.utcnow()}})
    get_collection("stock_movements").insert_one({
        "product_id": product["_id"],
        "quantity": quantity,
        "movement_type": "ADJUSTMENT",
        "user_id": ObjectId(current_user()["user_id"]),
        "notes": payload.get("reason"),
        "created_at": datetime.utcnow(),
    })
    return jsonify({"ok": True, "message": "Stock adjusted."})


@app.route("/api/expenses", methods=["GET", "POST"])
@login_required
def expenses_api():
    collection = get_collection("expenses")
    if request.method == "GET":
        rows = []
        for item in collection.find({}):
            row = serialize_document(item)
            row["user_id"] = str(item.get("user_id")) if item.get("user_id") else None
            rows.append(row)
        return jsonify(rows)
    payload = request.get_json(silent=True) or {}
    validation_error = validate_expense_payload(payload)
    if validation_error:
        return jsonify({"ok": False, "message": validation_error}), 400
    inserted = collection.insert_one({
        "category": str(payload["category"]).strip(),
        "amount": float(payload.get("amount") or 0),
        "description": str(payload.get("description") or "").strip(),
        "expense_date": datetime.fromisoformat(str(payload.get("expense_date"))),
        "user_id": ObjectId(current_user()["user_id"]),
        "created_at": datetime.utcnow(),
    })
    return jsonify({"ok": True, "message": "Expense recorded.", "expense_id": str(inserted.inserted_id)})


@app.route("/api/users")
@login_required
def users_api():
    rows = []
    for user in get_collection("users").find({}):
        row = serialize_document(user)
        row["user_id"] = str(user["_id"])
        rows.append(row)
    return jsonify(rows)


@app.route("/api/reports")
@login_required
def reports_api():
    report_type = request.args.get("type", "daily")
    db = get_db()
    sales = list(db.sales.find({}))
    if report_type == "daily":
        return jsonify({"total_sales": sum(s.get("total") or 0 for s in sales), "bill_count": len(sales), "discounts": sum(s.get("discount_amount") or 0 for s in sales)})
    return jsonify({"total_sales": sum(s.get("total") or 0 for s in sales), "bill_count": len(sales)})


@app.route("/api/purchases", methods=["GET", "POST"])
@login_required
def purchases_api():
    collection = get_collection("purchases")
    if request.method == "GET":
        return jsonify(serialize_documents(list(collection.find({}))))
    payload = request.get_json(silent=True) or {}
    supplier_id = payload.get("supplier_id")
    if not supplier_id:
        return jsonify({"ok": False, "message": "Supplier is required."}), 400
    items = payload.get("items") or []
    total = 0.0
    purchase_items = []
    for item in items:
        product = get_collection("products").find_one({"_id": ObjectId(item["product_id"])})
        if not product:
            return jsonify({"ok": False, "message": "Product not found."}), 400
        purchase_quantity = int(item.get("quantity") or 0)
        buying_price = float(item.get("buying_price") or 0)
        subtotal = purchase_quantity * buying_price
        total += subtotal
        purchase_items.append({
            "product_id": product["_id"],
            "quantity": purchase_quantity,
            "buying_price": buying_price,
            "subtotal": subtotal,
        })
        get_collection("products").update_one({"_id": product["_id"]}, {"$inc": {"current_stock": purchase_quantity}, "$set": {"updated_at": datetime.utcnow()}})
        get_collection("stock_movements").insert_one({
            "product_id": product["_id"],
            "quantity": purchase_quantity,
            "movement_type": "PURCHASE",
            "user_id": ObjectId(current_user()["user_id"]),
            "notes": "Stock-in purchase",
            "created_at": datetime.utcnow(),
        })
    inserted = collection.insert_one({
        "reference_number": f"PO-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}",
        "supplier_id": ObjectId(supplier_id),
        "user_id": ObjectId(current_user()["user_id"]),
        "items": purchase_items,
        "total_amount": total,
        "purchase_date": datetime.utcnow(),
        "notes": payload.get("notes") or "",
    })
    return jsonify({"ok": True, "message": "Purchase recorded.", "purchase_id": str(inserted.inserted_id)})


@app.route("/api/backup")
@login_required
def backup_api():
    db = get_db()
    export = {}
    for name in ["users", "products", "categories", "customers", "sales", "stock_movements", "suppliers", "purchases", "expenses"]:
        export[name] = list(db[name].find({}))
    payload = json.dumps(export, default=str, indent=2).encode("utf-8")
    return send_file(io.BytesIO(payload), mimetype="application/json", download_name="wenura_stores_backup.json")


try:
    create_indexes()
except Exception:
    pass


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)