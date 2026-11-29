import re
from datetime import datetime, timedelta, timezone
from functools import wraps

import jwt
from flask import Blueprint, current_app, g, jsonify, request

from app.extensions import db
from app.models import Budget, User

api = Blueprint("api", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@api.route("/")
def index():
    return jsonify({"status": "ok", "message": "Budget API is running"})


@api.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "healthy"}), 200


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


@api.route("/auth/register", methods=["POST"])
def register():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "JSON body required"}), 400

    email = body.get("email")
    password = body.get("password")
    if not isinstance(email, str) or len(email) > 254 or not EMAIL_RE.match(email):
        return jsonify({"error": "valid email required"}), 400
    if not isinstance(password, str) or not (8 <= len(password) <= 128):
        return jsonify({"error": "password must be 8-128 characters"}), 400

    email = email.strip().lower()
    if User.query.filter_by(email=email).first():
        return jsonify({"error": "email already registered"}), 409

    user = User(email=email)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return jsonify(user.to_dict()), 201


@api.route("/auth/login", methods=["POST"])
def login():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "JSON body required"}), 400

    email = body.get("email")
    password = body.get("password")
    if not isinstance(email, str) or not isinstance(password, str):
        return jsonify({"error": "email and password required"}), 400

    user = User.query.filter_by(email=email.strip().lower()).first()
    if user is None or not user.check_password(password):
        return jsonify({"error": "invalid email or password"}), 401

    return jsonify({"token": make_token(user), "user": user.to_dict()}), 200


@api.route("/auth/profile", methods=["GET"])
@token_required
def profile():
    return jsonify(g.current_user.to_dict()), 200


@api.route("/auth/profile", methods=["PATCH"])
@token_required
def update_profile():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "JSON body required"}), 400

    # only email is editable; any other key (role, password_hash, id) is ignored
    if "email" not in body:
        return jsonify({"error": "provide email"}), 400
    email = body.get("email")
    if not isinstance(email, str) or len(email) > 254 or not EMAIL_RE.match(email):
        return jsonify({"error": "valid email required"}), 400
    email = email.strip().lower()

    taken = User.query.filter_by(email=email).first()
    if taken and taken.id != g.current_user.id:
        return jsonify({"error": "email already registered"}), 409

    g.current_user.email = email
    db.session.commit()
    return jsonify(g.current_user.to_dict()), 200


MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def is_amount(value):
    # numbers only (bool is a subclass of int, so exclude it), and not negative
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0


def get_owned_budget(budget_id):
    """Return (budget, error_response). Order: 404, then 403."""
    budget = db.session.get(Budget, budget_id)
    if budget is None:
        return None, (jsonify({"error": "budget not found"}), 404)
    if budget.user_id != g.current_user.id:
        return None, (jsonify({"error": "forbidden"}), 403)
    return budget, None


@api.route("/budgets", methods=["POST"])
@token_required
def create_budget():
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "JSON body required"}), 400

    month = body.get("month")
    planned = body.get("planned")
    actual = body.get("actual", 0)

    if not isinstance(month, str) or not MONTH_RE.match(month):
        return jsonify({"error": "month must be in YYYY-MM format"}), 400
    if not is_amount(planned) or not is_amount(actual):
        return jsonify({"error": "planned and actual must be non-negative numbers"}), 400

    exists = Budget.query.filter_by(user_id=g.current_user.id, month=month).first()
    if exists:
        return jsonify({"error": f"budget already exists for {month}"}), 400

    # owner comes from the token, never from the request body
    budget = Budget(user_id=g.current_user.id, month=month, planned=planned, actual=actual)
    db.session.add(budget)
    db.session.commit()
    return jsonify(budget.to_dict()), 201


DEFAULT_PER_PAGE = 10
MAX_PER_PAGE = 50


def parse_positive_int(name, default, maximum=None):
    """Read a positive integer from the query string. Return (value, error)."""
    raw = request.args.get(name)
    if raw is None:
        return default, None
    try:
        value = int(raw)
    except ValueError:
        return None, f"{name} must be a positive integer"
    if value < 1:
        return None, f"{name} must be a positive integer"
    if maximum is not None and value > maximum:
        return None, f"{name} must be at most {maximum}"
    return value, None


@api.route("/budgets", methods=["GET"])
@token_required
def list_budgets():
    page, error = parse_positive_int("page", 1)
    if error:
        return jsonify({"error": error}), 400
    per_page, error = parse_positive_int("per_page", DEFAULT_PER_PAGE, MAX_PER_PAGE)
    if error:
        return jsonify({"error": error}), 400

    pagination = (
        Budget.query.filter_by(user_id=g.current_user.id)
        .order_by(Budget.month.desc())
        .paginate(page=page, per_page=per_page, error_out=False)
    )
    return jsonify(
        {
            "items": [b.to_dict() for b in pagination.items],
            "page": page,
            "per_page": per_page,
            "total": pagination.total,
            "pages": pagination.pages,
        }
    ), 200


@api.route("/budgets/<int:budget_id>", methods=["GET"])
@token_required
def get_budget(budget_id):
    budget, error = get_owned_budget(budget_id)
    if error:
        return error
    return jsonify(budget.to_dict()), 200


@api.route("/budgets/<int:budget_id>", methods=["PATCH"])
@token_required
def update_budget(budget_id):
    budget, error = get_owned_budget(budget_id)
    if error:
        return error

    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify({"error": "JSON body required"}), 400

    # only planned and actual are editable; id, user_id, month are ignored
    updates = {k: body[k] for k in ("planned", "actual") if k in body}
    if not updates:
        return jsonify({"error": "provide planned and/or actual"}), 400
    if not all(is_amount(v) for v in updates.values()):
        return jsonify({"error": "planned and actual must be non-negative numbers"}), 400

    for field, value in updates.items():
        setattr(budget, field, value)
    db.session.commit()
    return jsonify(budget.to_dict()), 200


@api.route("/budgets/<int:budget_id>", methods=["DELETE"])
@token_required
def delete_budget(budget_id):
    budget, error = get_owned_budget(budget_id)
    if error:
        return error
    db.session.delete(budget)
    db.session.commit()
    return "", 204


@api.route("/admin/users", methods=["GET"])
@token_required
@admin_required
def list_users():
    users = User.query.order_by(User.id).all()
    return jsonify([u.to_dict() for u in users]), 200


@api.app_errorhandler(404)
def handle_not_found(error):
    return jsonify({"error": "not found"}), 404


@api.app_errorhandler(405)
def handle_method_not_allowed(error):
    allow = ", ".join(error.valid_methods or [])
    return jsonify({"error": "method not allowed"}), 405, {"Allow": allow}


@api.app_errorhandler(500)
def handle_server_error(error):
    db.session.rollback()
    return jsonify({"error": "internal server error"}), 500


@api.app_errorhandler(400)
def handle_bad_request(error):
    return jsonify({"error": "bad request"}), 400


@api.app_errorhandler(401)
def handle_unauthorized(error):
    return jsonify({"error": "authentication required"}), 401


@api.app_errorhandler(403)
def handle_forbidden(error):
    return jsonify({"error": "forbidden"}), 403