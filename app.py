import io
import json
import os
import csv
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from datetime import datetime
from decimal import Decimal, InvalidOperation

from bson import ObjectId
from flask import (
    Flask,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for
)
from pymongo.errors import DuplicateKeyError, PyMongoError
from werkzeug.security import check_password_hash, generate_password_hash

from config import Config
from database import create_indexes, get_db, ping_database

try:
    from services.discount_service import calculate_discount_breakdown
except Exception:
    calculate_discount_breakdown = None

try:
    from utils.validators import (
        validate_customer_payload,
        validate_expense_payload,
        validate_product_payload,
        validate_stock_adjustment_payload,
    )
except Exception:
    validate_customer_payload = (
        validate_expense_payload
    ) = (
        validate_product_payload
    ) = (
        validate_stock_adjustment_payload
    ) = lambda *args, **kwargs: None


app = Flask(__name__)
app.config.from_object(Config)
app.secret_key = app.config["SECRET_KEY"]


# =========================================================
# HELPER FUNCTIONS
# =========================================================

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
    return float(
        Decimal(str(value or 0)).quantize(
            Decimal("0.01")
        )
    )


def ensure_db():
    if not Config.MONGO_URI:
        raise RuntimeError(
            "MONGO_URI is missing. Add it to the .env file before starting the app."
        )

    try:
        ping_database()
    except Exception as exc:
        raise RuntimeError(
            f"MongoDB connection failed: {exc}"
        ) from exc


def get_collection(name):
    ensure_db()
    return get_db()[name]


def login_required(view_func):

    def wrapper(*args, **kwargs):

        if not session.get("user"):
            return redirect(
                url_for("login_page")
            )

        return view_func(*args, **kwargs)

    wrapper.__name__ = view_func.__name__

    return wrapper


def role_required(*roles):

    def decorator(view_func):

        def wrapper(*args, **kwargs):

            user = current_user()

            if not user or user.get("role") not in roles:
                if request.path.startswith("/api/"):
                    return jsonify({
                        "ok": False,
                        "message": "You are not authorized to perform this action."
                    }), 403
                return redirect(
                    url_for("dashboard")
                )

            return view_func(*args, **kwargs)

        wrapper.__name__ = view_func.__name__

        return wrapper

    return decorator


# =========================================================
# CONTEXT
# =========================================================

@app.context_processor
def inject_user():
    return {
        "user": current_user()
    }


# =========================================================
# ERROR HANDLER
# =========================================================

@app.errorhandler(RuntimeError)
def handle_runtime_error(error):

    if request.path.startswith("/api/"):
        return jsonify({
            "ok": False,
            "message": str(error)
        }), 500

    return render_template(
        "login.html",
        error=str(error)
    )


@app.errorhandler(404)
def page_not_found(error):
    if request.path.startswith("/api/"):
        return jsonify({"ok": False, "message": "The requested API endpoint was not found."}), 404
    return render_template("404.html"), 404


@app.errorhandler(500)
def internal_server_error(error):
    if request.path.startswith("/api/"):
        return jsonify({"ok": False, "message": "The server could not complete that request."}), 500
    return render_template("500.html"), 500


# =========================================================
# HEALTH
# =========================================================

@app.route("/health")
def health_check():

    try:

        data = ping_database()

        return jsonify({
            "status": "ok",
            "database": "mongodb",
            "pong": data.get("ok")
        })

    except Exception as exc:

        return jsonify({
            "status": "error",
            "database": "mongodb",
            "message": str(exc)
        }), 500


# =========================================================
# PUBLIC HOME PAGE
# =========================================================

@app.route("/")
def index():
    # Home must remain the public Home page even after login.
    return render_template("home.html")


@app.route("/home")
def home_page():
    return render_template("home.html")


@app.route("/about")
def about_page():
    return render_template("about.html")


@app.route("/services")
def services_page():
    return render_template("services.html")


@app.route("/contact", methods=["GET", "POST"])
def contact_page():
    form = request.form.to_dict() if request.method == "POST" else {}
    error = None
    success = None
    if request.method == "POST":
        required_fields = ("name", "email", "phone", "message")
        if any(not form.get(field, "").strip() for field in required_fields):
            error = "Please complete every contact field."
        elif "@" not in form["email"] or "." not in form["email"].split("@")[-1]:
            error = "Please enter a valid email address."
        else:
            success = "Thanks. Your message has been recorded for this session. Email delivery is not enabled."
            form = {}
    return render_template("contact.html", form=form, error=error, success=success)


@app.route("/faq")
def faq_page():
    return render_template("faq.html")


# =========================================================
# MARKET PAGE
# =========================================================

@app.route("/market")
def market_page():

    products = []

    for product in get_collection(
        "products"
    ).find({
        "active": True
    }):

        category = None

        if product.get("category_id"):

            category = get_collection(
                "categories"
            ).find_one({
                "_id": product.get(
                    "category_id"
                ),
                "active": True
            })

        products.append({

            "product_id": str(
                product.get("_id")
            ),

            "product_name": product.get(
                "product_name",
                ""
            ),

            "barcode": str(
                product.get("barcode", "")
            ),

            "selling_price": float(
                product.get(
                    "selling_price"
                ) or 0
            ),

            "current_stock": int(
                product.get(
                    "current_stock"
                ) or 0
            ),

            "unit": product.get(
                "unit",
                "piece"
            ),

            "product_discount": float(
                product.get(
                    "product_discount"
                ) or 0
            ),

            "category_name": (
                category.get("name")
                if category
                else "Uncategorized"
            )
        })

    categories = sorted(
        list({
            product[
                "category_name"
            ]

            for product in products

            if product[
                "category_name"
            ]
        })
    )

    return render_template(
        "market.html",
        products=products,
        categories=categories
    )


# =========================================================
# PUBLIC PRODUCT DETAILS
# =========================================================

@app.route("/product/<product_id>")
def product_details(product_id):

    try:

        product = get_collection(
            "products"
        ).find_one({
            "_id": ObjectId(product_id),
            "active": True
        })

    except Exception:

        return render_template(
            "404.html"
        ), 404

    if not product:
        return render_template(
            "404.html"
        ), 404

    category_name = "Uncategorized"

    if product.get("category_id"):

        category = get_collection(
            "categories"
        ).find_one({
            "_id": product.get(
                "category_id"
            ),
            "active": True
        })

        if category:
            category_name = category.get(
                "name",
                "Uncategorized"
            )

    product_view = {
        "product_id":
            str(product.get("_id")),

        "product_name":
            product.get(
                "product_name",
                ""
            ),

        "barcode":
            str(
                product.get(
                    "barcode",
                    ""
                )
            ),

        "selling_price":
            float(
                product.get(
                    "selling_price"
                ) or 0
            ),

        "buying_price":
            float(
                product.get(
                    "buying_price"
                ) or 0
            ),

        "current_stock":
            int(
                product.get(
                    "current_stock"
                ) or 0
            ),

        "minimum_stock_level":
            int(
                product.get(
                    "minimum_stock_level"
                ) or 0
            ),

        "unit":
            product.get(
                "unit",
                "piece"
            ),

        "product_discount":
            float(
                product.get(
                    "product_discount"
                ) or 0
            ),

        
        "image_url": product.get("image_url", ""),"category_name":
            category_name
    }

    return render_template(
        "product_details.html",
        product=product_view
    )


# =========================================================
# LOGIN
# =========================================================

@app.route(
    "/login",
    methods=["GET", "POST"]
)
def login_page():

    error = None

    if request.method == "POST":

        username = (
            request.form.get(
                "username"
            ) or ""
        ).strip()

        password = (
            request.form.get(
                "password"
            ) or ""
        )

        try:

            user = get_collection(
                "users"
            ).find_one({
                "username": username,
                "active": True
            })

            if (
                user is None
                or not check_password_hash(
                    user.get(
                        "password_hash",
                        ""
                    ),
                    password
                )
            ):

                error = (
                    "Invalid username or password."
                )

            else:

                session["user"] = {

                    "user_id": str(
                        user["_id"]
                    ),

                    "username": user[
                        "username"
                    ],

                    "full_name": user.get(
                        "full_name",
                        user["username"]
                    ),

                    "role": user.get(
                        "role",
                        "CASHIER"
                    )
                }

                return redirect(
                    url_for("dashboard")
                )

        except Exception as exc:

            error = str(exc)

    return render_template(
        "login.html",
        error=error
    )


# =========================================================
# LOGOUT
# =========================================================

@app.route("/logout")
def logout():

    session.clear()

    return redirect(
        url_for("login_page")
    )


# =========================================================
# DASHBOARD
# =========================================================

@app.route("/dashboard")
@login_required
def dashboard():

    db = get_db()

    users_count = db.users.count_documents({})

    products_count = db.products.count_documents({
        "active": True
    })

    sales_count = db.sales.count_documents({})

    today_start = datetime.utcnow().replace(
        hour=0,
        minute=0,
        second=0,
        microsecond=0
    )

    today_sales = sum(
        (
            sale.get("total") or 0
        )
        for sale in db.sales.find({
            "sale_datetime": {
                "$gte": today_start
            }
        })
    )

    today_bills = db.sales.count_documents({
        "sale_datetime": {
            "$gte": today_start
        }
    })

    today_sales_documents = list(db.sales.find({
        "sale_datetime": {
            "$gte": today_start
        }
    }))
    today_profit = sum(
        (item.get("line_total", 0) or 0)
        - ((item.get("buying_price", 0) or 0) * (item.get("quantity", 0) or 0))
        for sale in today_sales_documents
        for item in sale.get("items", [])
    )
    today_expenses = sum(
        (expense.get("amount") or 0)
        for expense in db.expenses.find({"expense_date": {"$gte": today_start}})
    )
    today_profit -= today_expenses

    low_stock = db.products.count_documents({
        "active": True,
        "$expr": {
            "$lte": [
                "$current_stock",
                "$minimum_stock_level"
            ]
        }
    })

    monthly_sales = list(
        db.sales.aggregate([
            {
                "$match": {
                    "sale_datetime": {
                        "$gte": datetime.utcnow().replace(
                            month=1,
                            day=1,
                            hour=0,
                            minute=0,
                            second=0,
                            microsecond=0
                        )
                    }
                }
            },
            {
                "$group": {
                    "_id": {
                        "$dateToString": {
                            "format": "%Y-%m",
                            "date": "$sale_datetime"
                        }
                    },
                    "total_sales": {
                        "$sum": "$total"
                    }
                }
            },
            {
                "$sort": {
                    "_id": 1
                }
            }
        ])
    )

    recent_sales = list(
        db.sales.find({})
        .sort(
            "sale_datetime",
            -1
        )
        .limit(6)
    )

    best_sellers = list(db.sales.aggregate([
        {"$unwind": "$items"},
        {"$group": {
            "_id": "$items.product_id",
            "product_name": {"$first": "$items.product_name"},
            "total_qty": {"$sum": "$items.quantity"},
            "total_revenue": {"$sum": "$items.line_total"}
        }},
        {"$sort": {"total_qty": -1}},
        {"$limit": 5}
    ]))
    best_sellers = [
        {
            "product_name": item.get("product_name", "Unknown product"),
            "total_qty": item.get("total_qty", 0),
            "total_revenue": item.get("total_revenue", 0)
        }
        for item in best_sellers
    ]

    low_stock_products = list(
        db.products.find({
            "active": True,
            "$expr": {
                "$lte": [
                    "$current_stock",
                    "$minimum_stock_level"
                ]
            }
        }).limit(10)
    )

    metrics = {

        "today_sales": round(
            today_sales,
            2
        ),

        "today_bills": today_bills,

        "today_profit": round(
            today_profit,
            2
        ),

        "low_stock": low_stock,

        "total_products": products_count,

        "registered_customers":
            db.customers.count_documents({})
    }

    return render_template(
        "dashboard.html",

        metrics=metrics,

        low_stock_products=
            serialize_documents(
                low_stock_products
            ),

        recent_sales=
            serialize_documents(
                recent_sales
            ),

        best_sellers=
            best_sellers,

        monthly_sales=[
            {
                "month": item["_id"],
                "total_sales":
                    item["total_sales"]
            }

            for item
            in monthly_sales
        ]
    )


# =========================================================
# PRODUCTS PAGE
# =========================================================

@app.route("/products")
@login_required
@role_required("ADMIN")
def products_page():

    categories = list(
        get_collection(
            "categories"
        ).find({
            "active": True
        })
    )

    return render_template(
        "products.html",
        categories=
            serialize_documents(
                categories
            )
    )


# =========================================================
# CUSTOMERS PAGE
# =========================================================

@app.route("/customers")
@login_required
def customers_page():

    return render_template(
        "customers.html"
    )


# =========================================================
# POS PAGE
# =========================================================

@app.route("/pos")
@login_required
def pos_page():

    categories = list(
        get_collection(
            "categories"
        ).find({
            "active": True
        })
    )

    customers = list(
        get_collection(
            "customers"
        ).find({})
    )

    return render_template(
        "pos.html",

        categories=
            serialize_documents(
                categories
            ),

        customers=
            serialize_documents(
                customers
            )
    )


# =========================================================
# INVENTORY
# =========================================================

@app.route("/inventory")
@login_required
@role_required("ADMIN")
def inventory_page():

    return render_template(
        "inventory.html"
    )


# =========================================================
# PURCHASES
# =========================================================

@app.route("/purchases")
@login_required
@role_required("ADMIN")
def purchases_page():

    suppliers = list(
        get_collection(
            "suppliers"
        ).find({})
    )

    products = list(
        get_collection(
            "products"
        ).find({
            "active": True
        })
    )

    return render_template(
        "purchases.html",

        suppliers=
            serialize_documents(
                suppliers
            ),

        products=
            serialize_documents(
                products
            )
    )


# =========================================================
# SALES
# =========================================================

@app.route("/sales")
@login_required
def sales_page():

    return render_template(
        "sales.html"
    )


# =========================================================
# REPORTS
# =========================================================

@app.route("/reports")
@login_required
@role_required("ADMIN")
def reports_page():

    return render_template(
        "reports.html"
    )


# =========================================================
# EXPENSES
# =========================================================

@app.route("/expenses")
@login_required
@role_required("ADMIN")
def expenses_page():

    return render_template(
        "expenses.html"
    )


# =========================================================
# HOME SETTINGS
# =========================================================

@app.route("/home-settings")
@login_required
@role_required("ADMIN")
def home_settings_page():

    return render_template(
        "home_settings.html"
    )


# =========================================================
# USERS
# =========================================================

@app.route("/users")
@login_required
@role_required("ADMIN")
def users_page():

    return render_template(
        "users.html"
    )


# =========================================================
# PAYMENT HISTORY
# =========================================================

@app.route("/api/payment-history")
@login_required
def payment_history_api():
    sales = list(
        get_collection("sales")
        .find({})
        .sort("sale_datetime", -1)
    )

    rows = []

    for sale in sales:
        sale_datetime = sale.get("sale_datetime")
        if hasattr(sale_datetime, "strftime"):
            sale_datetime = sale_datetime.strftime("%Y-%m-%d %H:%M:%S")

        rows.append({
            "sale_id": str(sale.get("_id")),
            "bill_number": sale.get("bill_number", ""),
            "total": money(sale.get("total", 0)),
            "cash_received": money(sale.get("cash_received", 0)),
            "change_amount": money(sale.get("change_amount", 0)),
            "payment_method": sale.get("payment_method", "CASH"),
            "sale_datetime": sale_datetime
        })

    return jsonify(rows)



# =========================================================
# RECEIPT
# =========================================================

@app.route("/receipt/<sale_id>")
@login_required
def receipt_page(sale_id):

    try:

        sale = get_collection(
            "sales"
        ).find_one({
            "_id": ObjectId(
                sale_id
            )
        })

    except Exception:

        abort(404)

    if not sale:
        abort(404)

    return render_template(
        "receipt.html",
        sale=serialize_document(
            sale
        )
    )


# =========================================================
# CATEGORIES API
# =========================================================

@app.route(
    "/api/categories",
    methods=["GET", "POST", "PUT"]
)
@login_required
@role_required("ADMIN")
def categories_api():

    collection = get_collection(
        "categories"
    )

    if request.method == "GET":

        q = (
            request.args.get("q")
            or ""
        ).strip().lower()

        query = {
            "active": True
        }

        if q:

            query["name"] = {
                "$regex": q,
                "$options": "i"
            }

        return jsonify(
            serialize_documents(
                list(
                    collection.find(
                        query
                    )
                )
            )
        )

    payload = (
        request.get_json(
            silent=True
        ) or {}
    )

    name = (
        payload.get("name")
        or ""
    ).strip()

    if not name:

        return jsonify({
            "ok": False,
            "message":
                "Category name is required."
        }), 400

    discount = float(
        payload.get(
            "discount_percent"
        ) or 0
    )

    if discount < 0 or discount > 100:

        return jsonify({
            "ok": False,
            "message":
                "Discount must be between 0 and 100."
        }), 400

    if request.method == "POST":

        if collection.find_one({
            "name": {
                "$regex":
                    f"^{name}$",
                "$options": "i"
            }
        }):

            return jsonify({
                "ok": False,
                "message":
                    "Category already exists."
            }), 400

        item = {

            "name": name,

            "discount_percent":
                discount,

            "active": True,

            "created_at":
                datetime.utcnow(),

            "updated_at":
                datetime.utcnow()
        }

        result = collection.insert_one(
            item
        )

        return jsonify({

            "ok": True,

            "message":
                "Category created.",

            "category_id":
                str(
                    result.inserted_id
                )
        })

    category_id = payload.get(
        "category_id"
    )

    if not category_id:

        return jsonify({
            "ok": False,
            "message":
                "Category id is required."
        }), 400

    collection.update_one(

        {
            "_id":
                ObjectId(
                    category_id
                )
        },

        {
            "$set": {

                "name": name,

                "discount_percent":
                    discount,

                "updated_at":
                    datetime.utcnow()
            }
        }
    )

    return jsonify({
        "ok": True,
        "message":
            "Category updated."
    })


# =========================================================
# PRODUCTS API
# =========================================================

@app.route(
    "/api/products",
    methods=["GET", "POST", "PUT"]
)
@login_required
@role_required("ADMIN")
def products_api():

    collection = get_collection(
        "products"
    )

    if request.method == "GET":

        q = (
            request.args.get("q")
            or ""
        ).strip()

        category_id = request.args.get(
            "category_id"
        )

        query = {
            "active": True
        }

        if category_id:

            try:

                query[
                    "category_id"
                ] = ObjectId(
                    category_id
                )

            except Exception:

                query[
                    "category_id"
                ] = category_id

        if q:

            query["$or"] = [

                {
                    "product_name": {
                        "$regex": q,
                        "$options": "i"
                    }
                },

                {
                    "barcode": {
                        "$regex": q,
                        "$options": "i"
                    }
                }
            ]

        items = list(
            collection.find(
                query
            )
        )

        rows = []

        for item in items:

            row = serialize_document(
                item
            )

            category = get_collection(
                "categories"
            ).find_one({
                "_id":
                    item.get(
                        "category_id"
                    )
            })

            row[
                "category_name"
            ] = (
                category.get("name")
                if category
                else "Uncategorized"
            )

            row[
                "category_id"
            ] = (
                str(
                    item.get(
                        "category_id"
                    )
                )
                if item.get(
                    "category_id"
                )
                else None
            )

            row[
                "product_id"
            ] = str(
                item.get("_id")
            )

            rows.append(row)

        return jsonify(rows)

    payload = (
        request.get_json(
            silent=True
        ) or {}
    )

    validation_error = (
        validate_product_payload(
            payload
        )
    )

    if validation_error:

        return jsonify({
            "ok": False,
            "message":
                validation_error
        }), 400

    barcode = str(
        payload.get(
            "barcode"
        ) or ""
    ).strip()

    if (
        collection.find_one({
            "barcode": barcode,
            "active": True
        })
        and not payload.get(
            "product_id"
        )
    ):

        return jsonify({
            "ok": False,
            "message":
                "Barcode already exists."
        }), 400

    category_id = payload.get(
        "category_id"
    )

    try:

        category_object_id = ObjectId(
            category_id
        )

    except Exception:

        return jsonify({
            "ok": False,
            "message":
                "Invalid category."
        }), 400

    data = {

        "product_name":
            str(
                payload[
                    "product_name"
                ]
            ).strip(),

        "barcode":
            barcode,

        "category_id":
            category_object_id,

        "buying_price":
            float(
                payload.get(
                    "buying_price"
                ) or 0
            ),

        "selling_price":
            float(
                payload.get(
                    "selling_price"
                ) or 0
            ),

        "current_stock":
            int(
                payload.get(
                    "current_stock"
                ) or 0
            ),

        "minimum_stock_level":
            int(
                payload.get(
                    "minimum_stock_level"
                ) or 0
            ),

        "unit":
            str(
                payload.get(
                    "unit"
                ) or "piece"
            ).strip(),

        "product_discount":
            float(
                payload.get(
                    "product_discount"
                ) or 0
            ),

        
        "image_url": str(payload.get("image_url") or "").strip(),"expiry_date":
            payload.get(
                "expiry_date"
            ) or None,

        "active":
            True
    }

    if request.method == "POST":

        data[
            "created_at"
        ] = datetime.utcnow()

        data[
            "updated_at"
        ] = datetime.utcnow()

        inserted = collection.insert_one(
            data
        )

        return jsonify({

            "ok": True,

            "message":
                "Product created.",

            "product_id":
                str(
                    inserted.inserted_id
                )
        })

    product_id = payload.get(
        "product_id"
    )

    if not product_id:

        return jsonify({
            "ok": False,
            "message":
                "Product id is required."
        }), 400

    collection.update_one(

        {
            "_id":
                ObjectId(
                    product_id
                )
        },

        {
            "$set": {
                **data,
                "updated_at":
                    datetime.utcnow()
            }
        }
    )

    return jsonify({
        "ok": True,
        "message":
            "Product updated."
    })


# =========================================================
# PRODUCT DETAIL
# =========================================================

@app.route(
    "/api/products/<product_id>",
    methods=["GET", "DELETE"]
)
@login_required
@role_required("ADMIN")
def product_detail(product_id):

    collection = get_collection(
        "products"
    )

    try:

        item = collection.find_one({
            "_id":
                ObjectId(
                    product_id
                )
        })

    except Exception:

        return jsonify({
            "ok": False,
            "message":
                "Invalid product id."
        }), 400

    if not item:

        return jsonify({
            "ok": False,
            "message":
                "Product not found."
        }), 404

    if request.method == "DELETE":

        collection.update_one(

            {
                "_id":
                    item["_id"]
            },

            {
                "$set": {

                    "active": False,

                    "updated_at":
                        datetime.utcnow()
                }
            }
        )

        return jsonify({
            "ok": True,
            "message":
                "Product deactivated."
        })

    row = serialize_document(
        item
    )

    row[
        "product_id"
    ] = str(
        item["_id"]
    )

    row[
        "category_id"
    ] = (
        str(
            item.get(
                "category_id"
            )
        )
        if item.get(
            "category_id"
        )
        else None
    )

    return jsonify(row)


# =========================================================
# CUSTOMERS API
# =========================================================

@app.route(
    "/api/customers",
    methods=["GET", "POST", "PUT"]
)
@login_required
def customers_api():

    collection = get_collection(
        "customers"
    )

    if request.method == "GET":

        q = (
            request.args.get("q")
            or ""
        ).strip()

        query = {}

        if q:

            query["$or"] = [

                {
                    "name": {
                        "$regex": q,
                        "$options": "i"
                    }
                },

                {
                    "phone": {
                        "$regex": q,
                        "$options": "i"
                    }
                }
            ]

        rows = []

        for item in collection.find(
            query
        ):

            row = serialize_document(
                item
            )

            row[
                "customer_id"
            ] = str(
                item["_id"]
            )

            rows.append(row)

        return jsonify(rows)

    payload = (
        request.get_json(
            silent=True
        ) or {}
    )

    validation_error = (
        validate_customer_payload(
            payload
        )
    )

    if validation_error:

        return jsonify({
            "ok": False,
            "message":
                validation_error
        }), 400

    name = str(
        payload.get(
            "name"
        ) or ""
    ).strip()

    phone = str(
        payload.get(
            "phone"
        ) or ""
    ).strip()

    if request.method == "POST":

        if collection.find_one({
            "phone": phone
        }):

            return jsonify({
                "ok": False,
                "message":
                    "Customer phone already exists."
            }), 400

        inserted = collection.insert_one({

            "name":
                name,

            "phone":
                phone,

            "special_discount":
                float(
                    payload.get(
                        "special_discount"
                    ) or 0
                ),

            "total_purchases":
                0.0,

            "purchase_count":
                0,

            "created_at":
                datetime.utcnow(),

            "updated_at":
                datetime.utcnow()
        })

        return jsonify({

            "ok": True,

            "message":
                "Customer created.",

            "customer_id":
                str(
                    inserted.inserted_id
                )
        })

    customer_id = payload.get(
        "customer_id"
    )

    if not customer_id:

        return jsonify({
            "ok": False,
            "message":
                "Customer id is required."
        }), 400

    collection.update_one(

        {
            "_id":
                ObjectId(
                    customer_id
                )
        },

        {
            "$set": {

                "name":
                    name,

                "phone":
                    phone,

                "special_discount":
                    float(
                        payload.get(
                            "special_discount"
                        ) or 0
                    ),

                "updated_at":
                    datetime.utcnow()
            }
        }
    )

    return jsonify({
        "ok": True,
        "message":
            "Customer updated."
    })


# =========================================================
# POS SEARCH
# =========================================================

@app.route("/api/pos/search")
@login_required
def pos_search():

    term = (
        request.args.get("q")
        or ""
    ).strip()

    query = {
        "active": True
    }

    if term:

        category_ids = [

            x["_id"]

            for x
            in get_collection(
                "categories"
            ).find({
                "name": {
                    "$regex": term,
                    "$options": "i"
                }
            })
        ]

        query["$or"] = [

            {
                "product_name": {
                    "$regex":
                        term,
                    "$options":
                        "i"
                }
            },

            {
                "barcode": {
                    "$regex":
                        term,
                    "$options":
                        "i"
                }
            }
        ]

        if category_ids:
            query["$or"].append({
                "category_id": {
                    "$in":
                        category_ids
                }
            })

    rows = []

    for product in get_collection(
        "products"
    ).find(query):

        row = serialize_document(
            product
        )

        row[
            "product_id"
        ] = str(
            product["_id"]
        )

        category = get_collection(
            "categories"
        ).find_one({
            "_id":
                product.get(
                    "category_id"
                )
        })

        row[
            "category_name"
        ] = (
            category.get("name")
            if category
            else ""
        )

        row[
            "category_discount"
        ] = float(
            (
                category or {}
            ).get(
                "discount_percent"
            ) or 0
        )

        row[
            "discount_percent"
        ] = float(
            (
                category or {}
            ).get(
                "discount_percent"
            ) or 0
        )

        rows.append(row)

    return jsonify(rows)


# =========================================================
# POS CHECKOUT
# =========================================================

@app.route(
    "/api/pos/checkout",
    methods=["POST"]
)
@login_required
def pos_checkout():

    try:

        payload = (
            request.get_json(
                silent=True
            ) or {}
        )

        items = payload.get(
            "items"
        ) or []

        if not items:

            return jsonify({
                "ok": False,
                "message":
                    "Cart is empty."
            }), 400

        try:

            cash_received = float(
                payload.get(
                    "cash_received"
                ) or 0
            )

        except (
            TypeError,
            ValueError
        ):

            return jsonify({
                "ok": False,
                "message":
                    "Invalid cash amount."
            }), 400

        customer_id = str(
            payload.get(
                "customer_id"
            ) or ""
        ).strip()

        customer = None

        if customer_id:

            try:

                customer = get_collection(
                    "customers"
                ).find_one({
                    "_id":
                        ObjectId(
                            customer_id
                        )
                })

            except Exception:

                return jsonify({
                    "ok": False,
                    "message":
                        "Invalid customer."
                }), 400

            if customer is None:

                return jsonify({
                    "ok": False,
                    "message":
                        "Customer not found."
                }), 400

        subtotal = Decimal("0")

        total_discount = Decimal("0")

        sale_items = []

        for item in items:

            raw_product_id = str(
                item.get(
                    "product_id"
                ) or ""
            ).strip()

            if not raw_product_id:

                return jsonify({
                    "ok": False,
                    "message":
                        "Invalid product id."
                }), 400

            try:

                product_id = ObjectId(
                    raw_product_id
                )

            except Exception:

                return jsonify({
                    "ok": False,
                    "message":
                        "Invalid product id."
                }), 400

            product = get_collection(
                "products"
            ).find_one({
                "_id":
                    product_id
            })

            if (
                not product
                or not product.get(
                    "active",
                    True
                )
            ):

                return jsonify({
                    "ok": False,
                    "message":
                        "Product not found."
                }), 400

            try:

                quantity = int(
                    item.get(
                        "quantity"
                    ) or 0
                )

                selling_price = Decimal(
                    str(
                        product.get(
                            "selling_price"
                        )
                        or
                        item.get(
                            "selling_price"
                        )
                        or 0
                    )
                )

            except (
                TypeError,
                ValueError,
                InvalidOperation
            ):

                return jsonify({
                    "ok": False,
                    "message":
                        "Invalid product price or quantity."
                }), 400

            if quantity <= 0:

                return jsonify({
                    "ok": False,
                    "message":
                        "Invalid quantity."
                }), 400

            stock = int(
                product.get(
                    "current_stock"
                ) or 0
            )

            if stock < quantity:

                return jsonify({
                    "ok": False,
                    "message":
                        f"Insufficient stock for {product.get('product_name', 'product')}."
                }), 400

            line_subtotal = (
                selling_price
                * Decimal(quantity)
            )

            product_discount = Decimal(
                str(
                    product.get(
                        "product_discount"
                    ) or 0
                )
            )

            category = None

            if product.get(
                "category_id"
            ):

                category = get_collection(
                    "categories"
                ).find_one({
                    "_id":
                        product[
                            "category_id"
                        ]
                })

            category_discount = Decimal(
                str(
                    (
                        category or {}
                    ).get(
                        "discount_percent"
                    ) or 0
                )
            )

            effective_discount = max(
                product_discount,
                category_discount
            )

            effective_discount = max(
                Decimal("0"),
                min(
                    effective_discount,
                    Decimal("100")
                )
            )

            line_discount = (
                line_subtotal
                * effective_discount
                / Decimal("100")
            )

            line_after_discount = (
                line_subtotal
                - line_discount
            )

            sale_items.append({

                "product_id":
                    product_id,

                "product_name":
                    product.get(
                        "product_name",
                        ""
                    ),

                "quantity":
                    quantity,

                "unit_price":
                    float(
                        selling_price
                    ),

                "buying_price":
                    float(
                        product.get("buying_price") or 0
                    ),

                "discount_amount":
                    round(
                        float(
                            line_discount
                        ),
                        2
                    ),

                "line_total":
                    round(
                        float(
                            line_after_discount
                        ),
                        2
                    )
            })

            subtotal += line_subtotal

            total_discount += (
                line_discount
            )

        # CUSTOMER DISCOUNT

        customer_discount = Decimal(
            str(
                (
                    customer or {}
                ).get(
                    "special_discount"
                ) or 0
            )
        )

        customer_discount = max(
            Decimal("0"),
            min(
                customer_discount,
                Decimal("100")
            )
        )

        discounted_subtotal = (
            subtotal
            - total_discount
        )

        customer_discount_amount = (
            discounted_subtotal
            * customer_discount
            / Decimal("100")
        )

        total_discount += (
            customer_discount_amount
        )

        final_total = (
            subtotal
            - total_discount
        )

        if cash_received < float(
            final_total
        ):

            return jsonify({
                "ok": False,
                "message":
                    "Cash received is less than total."
            }), 400

        user = current_user()

        if (
            not user
            or not user.get(
                "user_id"
            )
        ):

            return jsonify({
                "ok": False,
                "message":
                    "User session expired. Please log in again."
            }), 401

        try:

            cashier_id = ObjectId(
                str(
                    user[
                        "user_id"
                    ]
                )
            )

        except Exception:

            return jsonify({
                "ok": False,
                "message":
                    "Invalid logged-in user."
            }), 400

        sales_collection = get_collection(
            "sales"
        )

        bill_number = (
            f"INV-"
            f"{datetime.utcnow().strftime('%Y%m%d%H%M%S')}-"
            f"{sales_collection.count_documents({}) + 1}"
        )

        sale_doc = {

            "bill_number":
                bill_number,

            "customer_id":
                (
                    ObjectId(
                        customer_id
                    )
                    if customer_id
                    else None
                ),

            "cashier_id":
                cashier_id,

            "items":
                sale_items,

            "subtotal":
                round(
                    float(subtotal),
                    2
                ),

            "discount_amount":
                round(
                    float(
                        total_discount
                    ),
                    2
                ),

            "total":
                round(
                    float(
                        final_total
                    ),
                    2
                ),

            "cash_received":
                round(
                    float(
                        cash_received
                    ),
                    2
                ),

            "change_amount":
                round(
                    float(
                        Decimal(
                            str(
                                cash_received
                            )
                        )
                        - final_total
                    ),
                    2
                ),

            "payment_method":
                "CASH",

            "sale_datetime":
                datetime.utcnow()
        }

        sale_id = (
            sales_collection
            .insert_one(
                sale_doc
            )
            .inserted_id
        )

        # UPDATE STOCK

        for item in sale_items:

            product_id = item[
                "product_id"
            ]

            quantity = int(
                item[
                    "quantity"
                ]
            )

            get_collection(
                "products"
            ).update_one(

                {
                    "_id":
                        product_id
                },

                {
                    "$inc": {
                        "current_stock":
                            -quantity
                    },

                    "$set": {
                        "updated_at":
                            datetime.utcnow()
                    }
                }
            )

            get_collection(
                "stock_movements"
            ).insert_one({

                "product_id":
                    product_id,

                "quantity":
                    -quantity,

                "movement_type":
                    "SALE",

                "user_id":
                    cashier_id,

                "sale_id":
                    sale_id,

                "notes":
                    "Sale completed",

                "created_at":
                    datetime.utcnow()
            })

        # UPDATE CUSTOMER

        if customer:

            get_collection(
                "customers"
            ).update_one(

                {
                    "_id":
                        customer["_id"]
                },

                {
                    "$inc": {

                        "total_purchases":
                            round(
                                float(
                                    final_total
                                ),
                                2
                            ),

                        "purchase_count":
                            1
                    },

                    "$set": {
                        "updated_at":
                            datetime.utcnow()
                    }
                }
            )

        return jsonify({

            "ok":
                True,

            "message":
                "Sale completed successfully.",

            "bill_number":
                bill_number,

            "sale_id":
                str(
                    sale_id
                ),

            "subtotal":
                round(
                    float(subtotal),
                    2
                ),

            "discount":
                round(
                    float(
                        total_discount
                    ),
                    2
                ),

            "total":
                round(
                    float(
                        final_total
                    ),
                    2
                ),

            "cash_received":
                round(
                    float(
                        cash_received
                    ),
                    2
                ),

            "change":
                round(
                    float(
                        Decimal(
                            str(
                                cash_received
                            )
                        )
                        - final_total
                    ),
                    2
                )
        })

    except Exception as exc:

        app.logger.exception(
            "POS checkout failed"
        )

        return jsonify({

            "ok":
                False,

            "message":
                f"Unable to complete sale: {exc}"
        }), 500

# =========================================================
# ONLINE CUSTOMER ORDERS
# =========================================================

@app.route(
    "/api/orders",
    methods=["POST"]
)
def create_online_order():

    try:

        payload = (
            request.get_json(
                silent=True
            ) or {}
        )

        items = (
            payload.get("items")
            or []
        )

        customer_name = (
            payload.get(
                "customer_name"
            )
            or ""
        ).strip()

        customer_phone = (
            payload.get(
                "customer_phone"
            )
            or ""
        ).strip()

        customer_email = (
            payload.get(
                "customer_email"
            )
            or ""
        ).strip()

        notes = (
            payload.get(
                "notes"
            )
            or ""
        ).strip()


        # -------------------------------------------------
        # VALIDATION
        # -------------------------------------------------

        if not items:

            return jsonify({
                "ok": False,
                "message":
                    "Your cart is empty."
            }), 400


        if not customer_name:

            return jsonify({
                "ok": False,
                "message":
                    "Customer name is required."
            }), 400


        if not customer_phone:

            return jsonify({
                "ok": False,
                "message":
                    "Customer phone number is required."
            }), 400


        # -------------------------------------------------
        # BUILD ORDER ITEMS
        # -------------------------------------------------

        order_items = []

        subtotal = Decimal("0")

        total_discount = Decimal("0")


        for item in items:

            raw_product_id = str(
                item.get(
                    "product_id"
                )
                or ""
            ).strip()


            if not raw_product_id:

                return jsonify({
                    "ok": False,
                    "message":
                        "Invalid product."
                }), 400


            try:

                product_id = ObjectId(
                    raw_product_id
                )

            except Exception:

                return jsonify({
                    "ok": False,
                    "message":
                        "Invalid product ID."
                }), 400


            product = get_collection(
                "products"
            ).find_one({
                "_id": product_id,
                "active": True
            })


            if not product:

                return jsonify({
                    "ok": False,
                    "message":
                        "One of the products is no longer available."
                }), 400


            try:

                quantity = int(
                    item.get(
                        "quantity"
                    ) or 0
                )

            except (
                TypeError,
                ValueError
            ):

                return jsonify({
                    "ok": False,
                    "message":
                        "Invalid quantity."
                }), 400


            if quantity <= 0:

                return jsonify({
                    "ok": False,
                    "message":
                        "Invalid quantity."
                }), 400


            # -------------------------------------------------
            # ALWAYS USE DATABASE PRICE
            # -------------------------------------------------

            selling_price = Decimal(
                str(
                    product.get(
                        "selling_price"
                    )
                    or 0
                )
            )


            stock = int(
                product.get(
                    "current_stock"
                )
                or 0
            )


            if stock < quantity:

                return jsonify({
                    "ok": False,
                    "message":
                        f"Insufficient stock for "
                        f"{product.get('product_name', 'product')}."
                }), 400


            line_subtotal = (
                selling_price
                *
                Decimal(quantity)
            )


            product_discount = Decimal(
                str(
                    product.get(
                        "product_discount"
                    )
                    or 0
                )
            )


            category = None


            if product.get(
                "category_id"
            ):

                category = get_collection(
                    "categories"
                ).find_one({
                    "_id":
                        product.get(
                            "category_id"
                        ),
                    "active": True
                })


            category_discount = Decimal(
                str(
                    (
                        category or {}
                    ).get(
                        "discount_percent"
                    )
                    or 0
                )
            )


            effective_discount = max(
                product_discount,
                category_discount
            )


            effective_discount = max(
                Decimal("0"),
                min(
                    effective_discount,
                    Decimal("100")
                )
            )


            line_discount = (
                line_subtotal
                *
                effective_discount
                /
                Decimal("100")
            )


            line_total = (
                line_subtotal
                -
                line_discount
            )


            order_items.append({

                "product_id":
                    product_id,

                "product_name":
                    product.get(
                        "product_name",
                        ""
                    ),

                "quantity":
                    quantity,

                "unit":
                    product.get(
                        "unit",
                        "piece"
                    ),

                "unit_price":
                    float(
                        selling_price
                    ),

                "discount_percent":
                    float(
                        effective_discount
                    ),

                "discount_amount":
                    round(
                        float(
                            line_discount
                        ),
                        2
                    ),

                "line_total":
                    round(
                        float(
                            line_total
                        ),
                        2
                    )

            })


            subtotal += (
                line_subtotal
            )


            total_discount += (
                line_discount
            )


        # -------------------------------------------------
        # FINAL TOTAL
        # -------------------------------------------------

        final_total = (
            subtotal
            -
            total_discount
        )


        # -------------------------------------------------
        # ORDER NUMBER
        # -------------------------------------------------

        orders_collection = get_collection(
            "orders"
        )


        order_number = (
            "ORD-"
            +
            datetime.utcnow().strftime(
                "%Y%m%d%H%M%S"
            )
            +
            "-"
            +
            str(
                orders_collection.count_documents({})
                + 1
            )
        )


        # -------------------------------------------------
        # CREATE ORDER
        # -------------------------------------------------

        order_doc = {

            "order_number":
                order_number,

            "customer_name":
                customer_name,

            "customer_phone":
                customer_phone,

            "customer_email":
                customer_email,

            "items":
                order_items,

            "subtotal":
                round(
                    float(subtotal),
                    2
                ),

            "discount_amount":
                round(
                    float(
                        total_discount
                    ),
                    2
                ),

            "total":
                round(
                    float(final_total),
                    2
                ),

            "payment_method":
                "CASH",

            "payment_status":
                "PENDING",

            "fulfillment_method":
                "STORE_PICKUP",

            "status":
                "PENDING",

            "notes":
                notes,

            "created_at":
                datetime.utcnow(),

            "updated_at":
                datetime.utcnow()

        }


        result = (
            orders_collection
            .insert_one(
                order_doc
            )
        )


        return jsonify({

            "ok":
                True,

            "message":
                "Order placed successfully.",

            "order_id":
                str(
                    result.inserted_id
                ),

            "order_number":
                order_number,

            "status":
                "PENDING",

            "payment_method":
                "CASH",

            "fulfillment_method":
                "STORE_PICKUP",

            "total":
                round(
                    float(
                        final_total
                    ),
                    2
                )

        })


    except Exception as exc:

        print(
            "ONLINE ORDER ERROR:",
            exc
        )

        return jsonify({

            "ok":
                False,

            "message":
                "Unable to place the order."

        }), 500

@app.route("/api/orders/<order_id>", methods=["PUT"])
@login_required
@role_required("ADMIN")
def update_online_order_status(order_id):

    try:
        order_id_obj = ObjectId(order_id)
    except Exception:
        return jsonify({
            "ok": False,
            "message": "Invalid order ID."
        }), 400

    data = request.get_json(silent=True) or {}

    new_status = str(
        data.get("status", "")
    ).strip().upper()

    allowed_statuses = {
        "PENDING",
        "CONFIRMED",
        "PREPARING",
        "READY",
        "COMPLETED",
        "CANCELLED"
    }

    if new_status not in allowed_statuses:
        return jsonify({
            "ok": False,
            "message": "Invalid order status."
        }), 400

    orders_collection = get_collection("orders")

    order = orders_collection.find_one({
        "_id": order_id_obj
    })

    if not order:
        return jsonify({
            "ok": False,
            "message": "Order not found."
        }), 404

    old_status = str(
        order.get("status", "PENDING")
    ).upper()

    now = datetime.utcnow()

    update_fields = {
        "status": new_status,
        "updated_at": now
    }

    # Keep a simple status history so the customer can see
    # when each stage was reached.
    history = list(
        order.get("status_history") or []
    )

    if old_status != new_status:

        history.append({
            "status": new_status,
            "changed_at": now
        })

        update_fields["status_history"] = history

    # Payment is cash at pickup in the current order flow.
    if new_status == "COMPLETED":
        update_fields["payment_status"] = "PAID"

    result = orders_collection.update_one(
        {"_id": order_id_obj},
        {"$set": update_fields}
    )

    if result.matched_count == 0:
        return jsonify({
            "ok": False,
            "message": "Unable to update order."
        }), 500

    updated = orders_collection.find_one({
        "_id": order_id_obj
    })

    return jsonify({
        "ok": True,
        "message": "Order status updated successfully.",
        "order": serialize_document(updated)
    })



# =========================================================
# CUSTOMER ORDER DETAIL / TRACKING
# =========================================================

@app.route("/api/my-orders/<order_id>", methods=["GET"])
def customer_order_detail(order_id):

    phone = (
        request.args.get("phone") or ""
    ).strip()

    if not phone:
        return jsonify({
            "ok": False,
            "message": "Phone number is required."
        }), 400

    try:
        oid = ObjectId(order_id)
    except Exception:
        return jsonify({
            "ok": False,
            "message": "Invalid order ID."
        }), 400

    order = get_collection("orders").find_one({
        "_id": oid,
        "customer_phone": phone
    })

    if not order:
        return jsonify({
            "ok": False,
            "message": "Order not found."
        }), 404

    return jsonify({
        "ok": True,
        "order": serialize_document(order)
    })


# =========================================================
# SALES API / PAYMENT HISTORY / CSV / PDF RECEIPT
# =========================================================

@app.route("/api/sales", methods=["GET"])
@login_required
def sales_api():
    try:
        sales = list(get_collection("sales").find({}).sort("sale_datetime", -1))
        result = []
        for sale in sales:
            row = serialize_document(sale)
            row["sale_id"] = str(sale["_id"])
            row["customer_name"] = "Walk-in"
            row["cashier_name"] = "Cashier"
            if sale.get("customer_id"):
                try:
                    c = get_collection("customers").find_one({"_id": sale["customer_id"]})
                    if c: row["customer_name"] = c.get("name", "Walk-in")
                except Exception: pass
            if sale.get("cashier_id"):
                try:
                    u = get_collection("users").find_one({"_id": sale["cashier_id"]})
                    if u: row["cashier_name"] = u.get("full_name", u.get("username", "Cashier"))
                except Exception: pass
            row["payment_method"] = sale.get("payment_method", "CASH")
            row["change"] = float(sale.get("change_amount", 0) or 0)
            result.append(row)
        return jsonify(result)
    except Exception as exc:
        app.logger.exception("Unable to load sales")
        return jsonify({"ok": False, "message": f"Unable to load sales: {exc}"}), 500


@app.route("/api/sales/export-csv", methods=["GET"])
@login_required
def sales_export_csv():
    try:
        sales = list(get_collection("sales").find({}).sort("sale_datetime", -1))
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["Bill Number","Customer","Cashier","Subtotal","Discount","Total","Cash Received","Change","Payment Method","Sale Date"])
        for sale in sales:
            customer = get_collection("customers").find_one({"_id": sale["customer_id"]}) if sale.get("customer_id") else None
            cashier = get_collection("users").find_one({"_id": sale["cashier_id"]}) if sale.get("cashier_id") else None
            dt = sale.get("sale_datetime")
            dt = dt.strftime("%Y-%m-%d %H:%M:%S") if hasattr(dt, "strftime") else str(dt or "")
            writer.writerow([
                sale.get("bill_number", ""),
                customer.get("name", "Walk-in") if customer else "Walk-in",
                cashier.get("full_name", cashier.get("username", "Cashier")) if cashier else "Cashier",
                float(sale.get("subtotal", 0) or 0),
                float(sale.get("discount_amount", 0) or 0),
                float(sale.get("total", 0) or 0),
                float(sale.get("cash_received", 0) or 0),
                float(sale.get("change_amount", 0) or 0),
                sale.get("payment_method", "CASH"),
                dt
            ])
        output.seek(0)
        return send_file(io.BytesIO(output.getvalue().encode("utf-8-sig")), mimetype="text/csv", as_attachment=True, download_name="wenura_sales_history.csv")
    except Exception as exc:
        app.logger.exception("CSV export failed")
        return jsonify({"ok": False, "message": f"CSV export failed: {exc}"}), 500


@app.route("/api/sales/<sale_id>/receipt", methods=["GET"])
@login_required
def sales_receipt_pdf(sale_id):
    try:
        sale = get_collection("sales").find_one({"_id": ObjectId(sale_id)})
    except Exception:
        return jsonify({"ok": False, "message": "Invalid sale ID."}), 400
    if not sale:
        return jsonify({"ok": False, "message": "Sale not found."}), 404

    customer = None
    cashier = None
    if sale.get("customer_id"):
        try: customer = get_collection("customers").find_one({"_id": sale["customer_id"]})
        except Exception: pass
    if sale.get("cashier_id"):
        try: cashier = get_collection("users").find_one({"_id": sale["cashier_id"]})
        except Exception: pass

    customer_name = customer.get("name", "Walk-in Customer") if customer else "Walk-in Customer"
    cashier_name = cashier.get("full_name", cashier.get("username", "Cashier")) if cashier else "Cashier"
    buffer = io.BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4
    y = height - 55

    pdf.setFont("Helvetica-Bold", 22); pdf.drawCentredString(width/2, y, "WENURA STORES")
    y -= 25; pdf.setFont("Helvetica", 10); pdf.drawCentredString(width/2, y, "SALES RECEIPT")
    y -= 35
    pdf.drawString(45,y,"Bill Number:"); pdf.drawString(140,y,str(sale.get("bill_number","")))
    y -= 18; pdf.drawString(45,y,"Customer:"); pdf.drawString(140,y,customer_name)
    y -= 18; pdf.drawString(45,y,"Cashier:"); pdf.drawString(140,y,cashier_name)
    y -= 18
    dt=sale.get("sale_datetime"); dt=dt.strftime("%Y-%m-%d %H:%M:%S") if hasattr(dt,"strftime") else str(dt or "")
    pdf.drawString(45,y,"Date:"); pdf.drawString(140,y,dt)
    y -= 30; pdf.line(45,y,width-45,y); y -= 20
    pdf.setFont("Helvetica-Bold",10); pdf.drawString(45,y,"Product"); pdf.drawString(300,y,"Qty"); pdf.drawString(350,y,"Price"); pdf.drawRightString(width-45,y,"Total")
    y -= 18; pdf.setFont("Helvetica",9)
    for item in sale.get("items",[]):
        if y < 80: pdf.showPage(); y=height-50; pdf.setFont("Helvetica",9)
        name=str(item.get("product_name","")); qty=int(item.get("quantity",0) or 0); price=float(item.get("unit_price",0) or 0); line=float(item.get("line_total",0) or 0)
        pdf.drawString(45,y,name[:38]); pdf.drawString(300,y,str(qty)); pdf.drawString(350,y,f"Rs. {price:.2f}"); pdf.drawRightString(width-45,y,f"Rs. {line:.2f}"); y-=17
    y-=10; pdf.line(45,y,width-45,y); y-=22
    subtotal=float(sale.get("subtotal",0) or 0); discount=float(sale.get("discount_amount",0) or 0); total=float(sale.get("total",0) or 0); cash=float(sale.get("cash_received",0) or 0); change=float(sale.get("change_amount",0) or 0)
    pdf.drawString(330,y,"Subtotal:"); pdf.drawRightString(width-45,y,f"Rs. {subtotal:.2f}"); y-=18
    pdf.drawString(330,y,"Discount:"); pdf.drawRightString(width-45,y,f"Rs. {discount:.2f}"); y-=22
    pdf.setFont("Helvetica-Bold",12); pdf.drawString(330,y,"TOTAL:"); pdf.drawRightString(width-45,y,f"Rs. {total:.2f}"); y-=22
    pdf.setFont("Helvetica",10); pdf.drawString(330,y,"Cash:"); pdf.drawRightString(width-45,y,f"Rs. {cash:.2f}"); y-=18
    pdf.drawString(330,y,"Change:"); pdf.drawRightString(width-45,y,f"Rs. {change:.2f}"); y-=45
    pdf.setFont("Helvetica-Bold",11); pdf.drawCentredString(width/2,y,"Thank you for shopping with WENURA STORES!")
    y-=18; pdf.setFont("Helvetica",9); pdf.drawCentredString(width/2,y,"Please keep this receipt for your records.")
    pdf.save(); buffer.seek(0)
    filename=str(sale.get("bill_number","receipt"))+".pdf"
    return send_file(buffer,mimetype="application/pdf",as_attachment=True,download_name=filename)


# =========================================================
# STOCK ADJUSTMENT
# =========================================================

@app.route(
    "/api/stock-adjustment",
    methods=["POST"]
)
@login_required
@role_required("ADMIN")
def stock_adjustment():

    payload = (
        request.get_json(
            silent=True
        ) or {}
    )

    validation_error = (
        validate_stock_adjustment_payload(
            payload
        )
    )

    if validation_error:

        return jsonify({
            "ok": False,
            "message":
                validation_error
        }), 400

    product = get_collection(
        "products"
    ).find_one({
        "_id":
            ObjectId(
                payload[
                    "product_id"
                ]
            )
    })

    if not product:

        return jsonify({
            "ok": False,
            "message":
                "Product not found."
        }), 404

    quantity = int(
        payload.get(
            "quantity"
        ) or 0
    )

    if (
        product.get(
            "current_stock",
            0
        )
        + quantity
        < 0
    ):

        return jsonify({
            "ok": False,
            "message":
                "Stock cannot go negative."
        }), 400

    get_collection(
        "products"
    ).update_one(

        {
            "_id":
                product["_id"]
        },

        {
            "$inc": {
                "current_stock":
                    quantity
            },

            "$set": {
                "updated_at":
                    datetime.utcnow()
            }
        }
    )

    get_collection(
        "stock_movements"
    ).insert_one({

        "product_id":
            product["_id"],

        "quantity":
            quantity,

        "movement_type":
            "ADJUSTMENT",

        "user_id":
            ObjectId(
                current_user()[
                    "user_id"
                ]
            ),

        "notes":
            payload.get(
                "reason"
            ),

        "created_at":
            datetime.utcnow()
    })

    return jsonify({
        "ok": True,
        "message":
            "Stock adjusted."
    })


# =========================================================
# EXPENSES API
# =========================================================

@app.route(
    "/api/expenses",
    methods=["GET", "POST"]
)
@login_required
@role_required("ADMIN")
def expenses_api():

    collection = get_collection(
        "expenses"
    )

    if request.method == "GET":

        rows = []

        for item in collection.find({}):

            row = serialize_document(
                item
            )

            row[
                "user_id"
            ] = (
                str(
                    item.get(
                        "user_id"
                    )
                )
                if item.get(
                    "user_id"
                )
                else None
            )

            rows.append(row)

        return jsonify(rows)

    payload = (
        request.get_json(
            silent=True
        ) or {}
    )

    validation_error = (
        validate_expense_payload(
            payload
        )
    )

    if validation_error:

        return jsonify({
            "ok": False,
            "message":
                validation_error
        }), 400

    inserted = collection.insert_one({

        "category":
            str(
                payload[
                    "category"
                ]
            ).strip(),

        "amount":
            float(
                payload.get(
                    "amount"
                ) or 0
            ),

        "description":
            str(
                payload.get(
                    "description"
                ) or ""
            ).strip(),

        "expense_date":
            datetime.fromisoformat(
                str(
                    payload.get(
                        "expense_date"
                    )
                )
            ),

        "user_id":
            ObjectId(
                current_user()[
                    "user_id"
                ]
            ),

        "created_at":
            datetime.utcnow()
    })

    return jsonify({

        "ok":
            True,

        "message":
            "Expense recorded.",

        "expense_id":
            str(
                inserted.inserted_id
            )
    })


# =========================================================
# USERS API
# =========================================================

@app.route("/api/users")
@login_required
@role_required("ADMIN")
def users_api():

    rows = []

    for user in get_collection(
        "users"
    ).find({}):

        row = serialize_document(
            user
        )

        row[
            "user_id"
        ] = str(
            user["_id"]
        )

        rows.append(row)

    return jsonify(rows)


# =========================================================
# REPORTS API
# =========================================================

@app.route("/api/reports")
@login_required
@role_required("ADMIN")
def reports_api():
    report_type = request.args.get("type", "daily")
    sales_collection = get_collection("sales")

    def sale_row(sale):
        customer_name = "Walk-in"
        cashier_name = "Cashier"

        customer_id = sale.get("customer_id")
        if customer_id:
            try:
                customer = get_collection("customers").find_one(
                    {"_id": customer_id}
                )
                if customer:
                    customer_name = customer.get("name", "Walk-in")
            except Exception:
                pass

        cashier_id = sale.get("cashier_id")
        if cashier_id:
            try:
                cashier = get_collection("users").find_one(
                    {"_id": cashier_id}
                )
                if cashier:
                    cashier_name = cashier.get(
                        "full_name",
                        cashier.get("username", "Cashier")
                    )
            except Exception:
                pass

        sale_datetime = sale.get("sale_datetime")
        if hasattr(sale_datetime, "strftime"):
            sale_datetime = sale_datetime.strftime("%Y-%m-%d %H:%M:%S")

        return {
            "sale_id": str(sale.get("_id")),
            "bill_number": sale.get("bill_number", ""),
            "customer_name": customer_name,
            "cashier_name": cashier_name,
            "subtotal": money(sale.get("subtotal", 0)),
            "discount_amount": money(sale.get("discount_amount", 0)),
            "total": money(sale.get("total", 0)),
            "cash_received": money(sale.get("cash_received", 0)),
            "change_amount": money(sale.get("change_amount", 0)),
            "payment_method": sale.get("payment_method", "CASH"),
            "sale_datetime": sale_datetime
        }

    if report_type == "daily":
        today_start = datetime.utcnow().replace(
            hour=0,
            minute=0,
            second=0,
            microsecond=0
        )
        sales = list(
            sales_collection.find({
                "sale_datetime": {
                    "$gte": today_start
                }
            }).sort("sale_datetime", -1)
        )
        return jsonify([sale_row(sale) for sale in sales])

    if report_type == "custom":
        start_date = request.args.get("start_date")
        end_date = request.args.get("end_date")

        if not start_date or not end_date:
            return jsonify({
                "ok": False,
                "message": "Start date and end date are required."
            }), 400

        try:
            start = datetime.fromisoformat(start_date)
            end = datetime.fromisoformat(end_date).replace(
                hour=23,
                minute=59,
                second=59,
                microsecond=999999
            )
        except ValueError:
            return jsonify({
                "ok": False,
                "message": "Invalid date format."
            }), 400

        sales = list(
            sales_collection.find({
                "sale_datetime": {
                    "$gte": start,
                    "$lte": end
                }
            }).sort("sale_datetime", -1)
        )

        rows = [sale_row(sale) for sale in sales]

        total_sales = sum(
            Decimal(str(row["total"])) for row in rows
        )
        total_discounts = sum(
            Decimal(str(row["discount_amount"])) for row in rows
        )
        cash_collected = sum(
            Decimal(str(row["cash_received"])) for row in rows
        )

        return jsonify({
            "ok": True,
            "sales": rows,
            "total_sales": money(total_sales),
            "bills": len(rows),
            "discounts": money(total_discounts),
            "cash_collected": money(cash_collected)
        })

    return jsonify({
        "ok": False,
        "message": "Invalid report type."
    }), 400

# =========================================================
# PURCHASES API
# =========================================================

@app.route(
    "/api/purchases",
    methods=["GET", "POST"]
)
@login_required
@role_required("ADMIN")
def purchases_api():

    collection = get_collection(
        "purchases"
    )

    if request.method == "GET":

        return jsonify(
            serialize_documents(
                list(
                    collection.find({})
                )
            )
        )

    payload = (
        request.get_json(
            silent=True
        ) or {}
    )

    supplier_id = payload.get(
        "supplier_id"
    )

    if not supplier_id:

        return jsonify({
            "ok": False,
            "message":
                "Supplier is required."
        }), 400

    items = payload.get(
        "items"
    ) or []

    total = 0.0

    purchase_items = []

    for item in items:

        product = get_collection(
            "products"
        ).find_one({
            "_id":
                ObjectId(
                    item[
                        "product_id"
                    ]
                )
        })

        if not product:

            return jsonify({
                "ok": False,
                "message":
                    "Product not found."
            }), 400

        purchase_quantity = int(
            item.get(
                "quantity"
            ) or 0
        )

        buying_price = float(
            item.get(
                "buying_price"
            ) or 0
        )

        subtotal = (
            purchase_quantity
            * buying_price
        )

        total += subtotal

        purchase_items.append({

            "product_id":
                product["_id"],

            "quantity":
                purchase_quantity,

            "buying_price":
                buying_price,

            "subtotal":
                subtotal
        })

        get_collection(
            "products"
        ).update_one(

            {
                "_id":
                    product["_id"]
            },

            {
                "$inc": {
                    "current_stock":
                        purchase_quantity
                },

                "$set": {
                    "updated_at":
                        datetime.utcnow()
                }
            }
        )

        get_collection(
            "stock_movements"
        ).insert_one({

            "product_id":
                product["_id"],

            "quantity":
                purchase_quantity,

            "movement_type":
                "PURCHASE",

            "user_id":
                ObjectId(
                    current_user()[
                        "user_id"
                    ]
                ),

            "notes":
                "Stock-in purchase",

            "created_at":
                datetime.utcnow()
        })

    inserted = collection.insert_one({

        "reference_number":
            f"PO-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}",

        "supplier_id":
            ObjectId(
                supplier_id
            ),

        "user_id":
            ObjectId(
                current_user()[
                    "user_id"
                ]
            ),

        "items":
            purchase_items,

        "total_amount":
            total,

        "purchase_date":
            datetime.utcnow(),

        "notes":
            payload.get(
                "notes"
            ) or ""
    })

    return jsonify({

        "ok":
            True,

        "message":
            "Purchase recorded.",

        "purchase_id":
            str(
                inserted.inserted_id
            )
    })


# =========================================================
# BACKUP
# =========================================================

@app.route("/api/backup")
@login_required
@role_required("ADMIN")
def backup_api():

    db = get_db()

    export = {}

    collections = [
        "users",
        "products",
        "categories",
        "customers",
        "sales",
        "stock_movements",
        "suppliers",
        "purchases",
        "expenses"
    ]

    for name in collections:

        export[name] = list(
            db[name].find({})
        )

    payload = json.dumps(
        export,
        default=str,
        indent=2
    ).encode("utf-8")

    return send_file(

        io.BytesIO(
            payload
        ),

        mimetype=
            "application/json",

        download_name=
            "wenura_stores_backup.json"
    )


# =========================================================
# DATABASE INDEXES
# =========================================================

try:

    create_indexes()

except Exception:

    pass


# =========================================================
# RUN APPLICATION
# =========================================================

@app.route("/payment-history")
@login_required
def payment_history_page():
    return render_template("payment_history.html")

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=5000,
        debug=True
    )