from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import current_app, g, jsonify, request

from app.extensions import db
from app.models import User


def make_token(user):
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc)
        + timedelta(minutes=current_app.config["JWT_EXPIRES_MINUTES"]),
    }
    return jwt.encode(payload, current_app.config["JWT_SECRET"], algorithm="HS256")


def token_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        parts = header.split()
        if len(parts) != 2 or parts[0] != "Bearer":
            return jsonify({"error": "authentication required"}), 401
        try:
            data = jwt.decode(
                parts[1],
                current_app.config["JWT_SECRET"],
                algorithms=["HS256"],
            )
        except jwt.InvalidTokenError:  # covers expired and tampered tokens
            return jsonify({"error": "invalid or expired token"}), 401
        try:
            user_id = int(data["sub"])
        except (KeyError, ValueError):
            return jsonify({"error": "invalid or expired token"}), 401
        user = db.session.get(User, user_id)
        if user is None:
            return jsonify({"error": "invalid or expired token"}), 401
        g.current_user = user
        return fn(*args, **kwargs)

    return wrapper


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        # g.current_user is loaded from the database on each request,
        # so a demoted admin loses access immediately, not at token expiry
        if g.current_user.role != "admin":
            return jsonify({"error": "admin only"}), 403
        return fn(*args, **kwargs)

    return wrapper
