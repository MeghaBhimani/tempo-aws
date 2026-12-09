import boto3
import pytest

from conftest import REGION


def register(client, email="a@example.com", password="secret123"):
    return client.post("/api/register", json={"email": email, "user_name": "A", "password": password})


def login(client, email="a@example.com", password="secret123"):
    return client.post("/api/login", json={"email": email, "password": password})


def test_health(client):
    assert client.get("/health").get_json() == {"status": "ok"}


def test_register_then_login(client):
    assert register(client).status_code == 201
    assert login(client).status_code == 200
    assert client.get("/api/me").get_json()["email"] == "a@example.com"


def test_password_is_stored_hashed(client):
    register(client)
    item = boto3.resource("dynamodb", region_name=REGION).Table("Login").get_item(
        Key={"email": "a@example.com"})["Item"]
    assert item["password"].startswith("$2")   # bcrypt hash, not the password


def test_wrong_password_rejected(client):
    register(client)
    assert login(client, password="wrong-pass").status_code == 401


def test_plain_text_password_in_db_is_rejected(client):
    boto3.resource("dynamodb", region_name=REGION).Table("Login").put_item(
        Item={"email": "old@example.com", "user_name": "Old", "password": "secret123"})
    assert login(client, email="old@example.com").status_code == 401


@pytest.mark.parametrize("method,url", [
    ("get", "/api/subscriptions"),
    ("post", "/api/subscribe"),
    ("delete", "/api/unsubscribe"),
    ("get", "/api/me"),
])
def test_protected_routes_need_login(client, method, url):
    assert getattr(client, method)(url, json={}).status_code == 401


def test_cannot_read_another_users_subscriptions(client):
    register(client, email="victim@example.com")
    login(client, email="victim@example.com")
    client.post("/api/subscribe", json={"artist": "X", "title": "Song", "album": "Al"})
    client.post("/api/logout")

    register(client, email="attacker@example.com")
    login(client, email="attacker@example.com")
    # The email in the query string is ignored; the session decides whose data comes back
    items = client.get("/api/subscriptions?email=victim@example.com").get_json()["items"]
    assert items == []


def test_bad_json_returns_400_not_500(client):
    r = client.post("/api/login", data="not json", content_type="application/json")
    assert r.status_code == 400
