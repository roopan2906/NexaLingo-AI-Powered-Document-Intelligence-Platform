def test_register_login_me(client):
    r = client.post("/api/auth/register", json={"email": "New@Example.com", "full_name": "New User", "password": "Secret123"})
    assert r.status_code == 201
    body = r.json()
    assert body["user"]["email"] == "new@example.com"
    assert "hashed_password" not in body["user"]

    r = client.post("/api/auth/login", json={"email": "new@example.com", "password": "Secret123"})
    assert r.status_code == 200
    token = r.json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200 and me.json()["full_name"] == "New User"


def test_duplicate_and_weak_passwords(client):
    payload = {"email": "a@example.com", "full_name": "A", "password": "Secret123"}
    assert client.post("/api/auth/register", json=payload).status_code == 201
    assert client.post("/api/auth/register", json=payload).status_code == 409
    for bad in ("short1", "alllettersnodigit", "12345678901"):
        r = client.post("/api/auth/register", json={**payload, "email": "b@example.com", "password": bad})
        assert r.status_code == 422


def test_wrong_password_and_protected_routes(client, auth):
    assert client.post("/api/auth/login", json={"email": "alice@example.com", "password": "Wrong1234"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "Wrong1234"}).status_code == 401
    for path in ("/api/auth/me", "/api/documents", "/api/dashboard/overview", "/api/reports", "/api/chat/sessions"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers={"Authorization": "Bearer not-a-token"}).status_code == 401


def test_password_is_hashed_with_bcrypt(client, auth):
    from app.database import SessionLocal
    from app.models import User

    with SessionLocal() as db:
        u = db.query(User).first()
        assert u.hashed_password.startswith("$2") and "Passw0rdX" not in u.hashed_password


def test_logout_revokes_token(client, auth):
    assert client.post("/api/auth/logout", headers=auth).status_code == 204
    assert client.get("/api/auth/me", headers=auth).status_code == 401


def test_update_profile_and_password(client, auth):
    r = client.patch("/api/auth/me", headers=auth, json={"full_name": "Alice Cooper", "preferred_language": "fr"})
    assert r.status_code == 200 and r.json()["full_name"] == "Alice Cooper" and r.json()["preferred_language"] == "fr"
    assert client.patch("/api/auth/me", headers=auth, json={"current_password": "nope", "new_password": "Newpass123"}).status_code == 400
    assert client.patch("/api/auth/me", headers=auth, json={"current_password": "Passw0rdX", "new_password": "Newpass123"}).status_code == 200
    assert client.post("/api/auth/login", json={"email": "alice@example.com", "password": "Newpass123"}).status_code == 200
    assert client.patch("/api/auth/me", headers=auth, json={"preferred_language": "xx"}).status_code == 422


def test_rate_limiter(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    monkeypatch.setattr(settings, "auth_rate_limit_per_minute", 3)
    codes = [client.post("/api/auth/login", json={"email": "x@example.com", "password": "Wrong1234"}).status_code for _ in range(5)]
    assert codes[:3] == [401, 401, 401] and 429 in codes[3:]
