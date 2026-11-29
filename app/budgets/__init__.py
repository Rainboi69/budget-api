from flask import Blueprint

budgets_bp = Blueprint("budgets_bp", __name__)

from app.budgets import routes  # This imports your routes and registers them on the blueprint
