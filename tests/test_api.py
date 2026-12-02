from app.extensions import db
from app.models import User
from tests.conftest import auth_headers


def make_budget(client, headers, month="2027-01", planned=1000, actual=900):
    return client.post("/budgets", headers=headers, json={"month": month, "planned": planned, "actual": actual})


def test_no_token_is_401(client):
    resp = client.get("/budgets")
    assert resp.status_code == 401
    assert resp.get_json() == {"error": "authentication required"}


def test_tampered_token_is_401(client):
    good = auth_headers(client, "a@example.com")["Authorization"]
    resp = client.get("/budgets", headers={"Authorization": good[:-1] + "x"})
    assert resp.status_code == 401


def test_non_owner_gets_403_and_nothing_changes(client):
    alice = auth_headers(client, "alice@example.com")
    bob = auth_headers(client, "bob@example.com")
    budget_id = make_budget(client, alice).get_json()["id"]
    url = f"/budgets/{budget_id}"

    assert client.get(url, headers=bob).status_code == 403
    assert client.patch(url, headers=bob, json={"planned": 1}).status_code == 403
    assert client.delete(url, headers=bob).status_code == 403

    resp = client.get(url, headers=alice)
    assert resp.status_code == 200
    assert resp.get_json()["planned"] == 1000


def test_missing_budget_is_404(client):
    alice = auth_headers(client, "alice@example.com")
    assert client.get("/budgets/999", headers=alice).status_code == 404


def test_infinity_is_rejected(client):
    alice = auth_headers(client, "alice@example.com")
    resp = client.post(
        "/budgets",
        headers=alice,
        data='{"month": "2027-01", "planned": Infinity, "actual": 0}',
        content_type="application/json",
    )
    assert resp.status_code == 400


def test_pagination(client):
    alice = auth_headers(client, "alice@example.com")
    for month in ["2027-01", "2027-02", "2027-03"]:
        assert make_budget(client, alice, month=month).status_code == 201

    page1 = client.get("/budgets?page=1&per_page=2", headers=alice).get_json()
    assert len(page1["items"]) == 2
    assert (page1["total"], page1["pages"], page1["per_page"]) == (3, 2, 2)

    past_end = client.get("/budgets?page=99&per_page=2", headers=alice)
    assert past_end.status_code == 200
    assert past_end.get_json()["items"] == []

    assert client.get("/budgets?per_page=abc", headers=alice).status_code == 400


def test_admin_route(client, app):
    user = auth_headers(client, "user@example.com")
    admin = auth_headers(client, "admin@example.com")
    assert client.get("/admin/users", headers=user).status_code == 403

    db.session.execute(db.update(User).where(User.email == "admin@example.com").values(role="admin"))
    db.session.commit()

    resp = client.get("/admin/users", headers=admin)
    assert resp.status_code == 200
    assert all(set(u) == {"id", "email"} for u in resp.get_json())
