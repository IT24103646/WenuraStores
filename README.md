# WENURA STORES POS SYSTEM

WENURA STORES is a grocery-store POS system built with Flask and MongoDB Atlas. It includes authentication, role-based access, product management, sales, receipts, stock tracking, reporting, inventory, suppliers, customer discounts, and backup export support.

## 1. Python version

- Python 3.11+

## 2. Create a virtual environment

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

## 3. Install dependencies

```powershell
pip install -r requirements.txt
```

## 4. Create a MongoDB Atlas cluster

1. Create a MongoDB Atlas account.
2. Create a cluster.
3. Create a database user with a strong password.
4. Set Network Access to allow your current IP or use 0.0.0.0/0 for testing.
5. Copy the MongoDB Atlas connection string.

Example connection string:

```env
MONGO_URI=mongodb+srv://USERNAME:PASSWORD@CLUSTER.mongodb.net/?retryWrites=true&w=majority
```

## 5. Configure environment variables

Create a `.env` file in the project root and set:

```env
MONGO_URI=mongodb+srv://USERNAME:PASSWORD@CLUSTER.mongodb.net/?retryWrites=true&w=majority
MONGO_DATABASE=wenura_stores
SECRET_KEY=change-this-secret
ADMIN_USERNAME=admin
ADMIN_PASSWORD=change-this-password
APP_NAME=WENURA STORES
ADDRESS=123 Main Street, Colombo 03
PHONE=+94 11 234 5678
```

## 6. Seed the database

```powershell
python seed.py
```

This creates the default admin user and sample data only if they do not already exist.

## 7. Run the app

```powershell
python app.py
```

Open:

http://127.0.0.1:5000/

## 8. Default login

- Admin: admin / admin123
- Cashier: cashier / cashier123

The default admin and cashier users are created in MongoDB on first run or via `seed.py`.

## 9. Features

- Cash-only POS flow
- Barcode scanning and product search
- Product and category management
- Customer system with discount support
- Inventory and stock tracking
- Supplier and purchase records
- Daily and monthly sales reports
- Expense tracking
- Dashboard overview
- Backup JSON export
- Receipt generation

## 10. Backup

Admins can use the backup export route to download a MongoDB-friendly JSON backup of the main collections.

## 11. Notes

- `.env` is intentionally not committed.
- Never expose credentials in source code.
- The project expects MongoDB Atlas to be available when route logic accesses the database.
