from flask import request, jsonify, g
from app.extensions import db
from app.models import Budget
from app.security import token_required
from app.budgets import budgets_bp
from app.validation import MONTH_RE, is_amount




@budgets_bp.route("/budgets", methods=["POST"])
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

    budget = Budget(user_id=g.current_user.id, month=month, planned=planned, actual=actual)
    db.session.add(budget)
    db.session.commit()

    return jsonify(budget.to_dict()), 201
