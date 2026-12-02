import pytest

from app import create_app
from app.extensions import db


@pytest.fixture()
def app():
    app = create_app("testing")
    # the testing config reads JWT_SECRET from the environment, which pytest doesn't load
    app.config["JWT_SECRET"] = "test-secret-that-is-at-least-32-bytes-long"
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


PASSWORD = "CheckPass123!"


def auth_headers(client, email):
    """Register (ignored if it already exists) and log in; return the Authorization header."""
    client.post("/auth/register", json={"email": email, "password": PASSWORD})
    resp = client.post("/auth/login", json={"email": email, "password": PASSWORD})
    return {"Authorization": f"Bearer {resp.get_json()['token']}"}
