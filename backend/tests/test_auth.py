def test_login_and_me(client, auth):
    r = client.get("/api/auth/me", headers=auth)
    assert r.status_code == 200
    assert r.json()["role"] == "admin"


def test_bad_password(client):
    r = client.post("/api/auth/login", json={"email": "admin@nirmaan.local", "password": "nope"})
    assert r.status_code == 401


def test_requires_token(client):
    assert client.get("/api/auth/me").status_code == 401


def test_health(client):
    assert client.get("/api/health").json() == {"ok": True}


def test_login_throttle_and_headers(client):
    from app.api import auth as a

    a._FAILS.clear()
    for _ in range(10):
        assert client.post("/api/auth/login", json={"email": "x@y.z", "password": "bad"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "x@y.z", "password": "bad"}).status_code == 429
    a._FAILS.clear()
    r = client.get("/api/health")
    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["Cache-Control"] == "no-store"
