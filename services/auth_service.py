from typing import Optional

from bson import ObjectId
from werkzeug.security import check_password_hash

from database import get_db


def authenticate_user(username: str, password: str):
    if not username or not password:
        return None
    user = get_db().users.find_one({"username": username.strip(), "active": True})
    if not user:
        return None
    if not check_password_hash(user.get("password_hash", ""), password):
        return None
    return user


def get_user_by_id(user_id: str):
    try:
        return get_db().users.find_one({"_id": ObjectId(user_id)})
    except Exception:
        return None


def require_role(user: Optional[dict], allowed_roles):
    if not user:
        return False
    return user.get("role") in allowed_roles
