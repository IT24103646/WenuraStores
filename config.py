import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "wenura-dev-secret")

    APP_NAME = os.getenv("APP_NAME", "WENURA STORES")
    ADDRESS = os.getenv("ADDRESS", "123 Main Street, Colombo 03")
    PHONE = os.getenv("PHONE", "+94 11 234 5678")

    # MongoDB Atlas
    MONGO_URI = os.getenv("MONGO_URI")
    MONGO_DATABASE = os.getenv("MONGO_DATABASE", "wenura_stores")

    # Demo/Admin credentials
    ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")