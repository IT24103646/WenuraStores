from werkzeug.security import generate_password_hash

from config import Config
from database import get_db, ping_database


print("Connecting to MongoDB...")

# Test MongoDB connection
ping_database()

# Get database
db = get_db()

print("Connected successfully!")


# ==========================================
# DELETE OLD DEMO USERS
# ==========================================

db.users.delete_many({
    "username": {
        "$in": ["admin", "cashier"]
    }
})


# ==========================================
# CREATE ADMIN USER
# ==========================================

admin_user = {
    "username": "admin",
    "password_hash": generate_password_hash("admin123"),
    "full_name": "System Administrator",
    "role": "ADMIN",
    "active": True
}


# ==========================================
# CREATE CASHIER USER
# ==========================================

cashier_user = {
    "username": "cashier",
    "password_hash": generate_password_hash("cashier123"),
    "full_name": "Cashier",
    "role": "CASHIER",
    "active": True
}


# ==========================================
# INSERT USERS
# ==========================================

db.users.insert_one(admin_user)
db.users.insert_one(cashier_user)


# ==========================================
# SUCCESS MESSAGE
# ==========================================

print()
print("================================")
print("Users created successfully!")
print("================================")
print("Admin  : admin / admin123")
print("Cashier: cashier / cashier123")
print("================================")