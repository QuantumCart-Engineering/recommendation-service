import base64
import hashlib
import hmac
import json
import os

os.environ["RECOMMENDATION_SKIP_STARTUP"] = "1"
os.environ.setdefault("JWT_SECRET", "test-recommendation-jwt-secret")
# minimal env for config import
os.environ.setdefault("DB_HOST", "127.0.0.1")
os.environ.setdefault("DB_PORT", "3306")
os.environ.setdefault("DB_USER", "u")
os.environ.setdefault("DB_PASSWORD", "p")
os.environ.setdefault("DB_NAME", "db")
os.environ.setdefault("DB_ROOT_USER", "root")
os.environ.setdefault("DB_ROOT_PASSWORD", "root")

from fastapi.testclient import TestClient
from app.main import create_app


class FakeSvc:
    def personalized(self, user_id=None, limit=10):
        return {"items": [{"id": "p1", "name": "P1"}], "personalized": bool(user_id), "algorithm": "test"}

    def similar_products(self, product_id, limit=8):
        return {"productId": product_id, "items": [{"id": "p2"}], "algorithm": "test"}

    def frequently_bought_together(self, product_id, limit=8):
        return {"productId": product_id, "items": [{"id": "p3"}], "algorithm": "test"}

    def trending(self, limit=10, days=30):
        return {"items": [{"id": "p4"}], "windowDays": days, "algorithm": "test"}

    def best_sellers(self, limit=10):
        return {"items": [{"id": "p5"}], "algorithm": "test"}

    def recently_viewed(self, user_id, anonymous_id, limit=10):
        return [{"id": "p6"}]

    def track_view(self, product_id, user_id, anonymous_id):
        return {"tracked": True, "productId": product_id}

    def admin_summary(self):
        return {"catalogProducts": 1, "trending": [], "bestSellers": []}


def make_client():
    app = create_app()
    app.state.recommendation_service = FakeSvc()
    return TestClient(app)


def test_health():
    client = make_client()
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["data"]["status"] == "UP"


def test_personalized():
    client = make_client()
    r = client.get("/api/v1/recommendations/personalized?limit=5")
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is True
    assert body["data"]["items"][0]["id"] == "p1"


def test_similar():
    client = make_client()
    r = client.get("/api/v1/recommendations/similar/p1")
    assert r.status_code == 200
    assert r.json()["data"]["productId"] == "p1"


def test_fbt():
    client = make_client()
    r = client.get("/api/v1/recommendations/frequently-bought-together/p1")
    assert r.status_code == 200
    assert r.json()["data"]["items"][0]["id"] == "p3"


def test_trending_and_best_sellers():
    client = make_client()
    assert client.get("/api/v1/recommendations/trending").json()["data"]["items"][0]["id"] == "p4"
    assert client.get("/api/v1/recommendations/best-sellers").json()["data"]["items"][0]["id"] == "p5"


def test_recently_viewed_and_track():
    client = make_client()
    r = client.get("/api/v1/recommendations/recently-viewed?anonymousId=a1")
    assert r.status_code == 200
    assert r.json()["data"]["items"][0]["id"] == "p6"
    r2 = client.post("/api/v1/recommendations/track-view", json={"productId": "p1", "anonymousId": "a1"})
    assert r2.status_code == 200
    assert r2.json()["data"]["tracked"] is True


def make_token(user_id="customer-123", secret="test-recommendation-jwt-secret", exp=4102444800):
    def b64(data):
        return base64.urlsafe_b64encode(json.dumps(data, separators=(",", ":")).encode()).rstrip(b"=").decode()

    header = b64({"alg": "HS256", "typ": "JWT"})
    payload = b64({"userId": user_id, "role": "CUSTOMER", "exp": exp})
    signing_input = f"{header}.{payload}".encode()
    signature = base64.urlsafe_b64encode(
        hmac.new(secret.encode(), signing_input, hashlib.sha256).digest()
    ).rstrip(b"=").decode()
    return f"{header}.{payload}.{signature}"


def test_authenticated_track_view_uses_verified_token_user_id():
    calls = []
    svc = FakeSvc()
    svc.track_view = lambda product_id, user_id, anonymous_id: calls.append(
        (product_id, user_id, anonymous_id)
    ) or {"tracked": True}
    app = create_app()
    app.state.recommendation_service = svc
    client = TestClient(app)

    r = client.post(
        "/api/v1/recommendations/track-view",
        json={"productId": "p1", "anonymousId": "anon-1", "userId": "spoofed"},
        headers={
            "Authorization": f"Bearer {make_token('customer-abc')}",
            "x-user-id": "spoofed-header",
        },
    )
    assert r.status_code == 200
    assert calls == [("p1", "customer-abc", "anon-1")]


def test_guest_track_view_keeps_anonymous_only():
    calls = []
    svc = FakeSvc()
    svc.track_view = lambda product_id, user_id, anonymous_id: calls.append(
        (product_id, user_id, anonymous_id)
    ) or {"tracked": True}
    app = create_app()
    app.state.recommendation_service = svc
    client = TestClient(app)

    r = client.post(
        "/api/v1/recommendations/track-view",
        json={"productId": "p1", "anonymousId": "anon-guest"},
    )
    assert r.status_code == 200
    assert calls == [("p1", None, "anon-guest")]


def test_invalid_or_expired_token_rejected():
    client = make_client()
    r = client.post(
        "/api/v1/recommendations/track-view",
        json={"productId": "p1"},
        headers={"Authorization": f"Bearer {make_token(secret='wrong-secret')}"},
    )
    assert r.status_code == 401
    r2 = client.post(
        "/api/v1/recommendations/track-view",
        json={"productId": "p1"},
        headers={"Authorization": f"Bearer {make_token(exp=1)}"},
    )
    assert r2.status_code == 401


def test_authenticated_personalized_and_recently_viewed_use_token_user_id():
    calls = []
    svc = FakeSvc()
    svc.personalized = lambda user_id, limit=10: calls.append(("personalized", user_id)) or {
        "items": [],
        "personalized": bool(user_id),
    }
    svc.recently_viewed = lambda user_id, anonymous_id, limit=10: calls.append(
        ("recently-viewed", user_id, anonymous_id)
    ) or []
    app = create_app()
    app.state.recommendation_service = svc
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {make_token('customer-xyz')}"}

    assert client.get("/api/v1/recommendations/personalized", headers=headers).status_code == 200
    assert client.get(
        "/api/v1/recommendations/recently-viewed?anonymousId=anon-1", headers=headers
    ).status_code == 200
    assert calls == [
        ("personalized", "customer-xyz"),
        ("recently-viewed", "customer-xyz", "anon-1"),
    ]


def test_admin_summary():
    client = make_client()
    r = client.get("/api/v1/recommendations/admin/summary")
    assert r.status_code == 200
    assert r.json()["data"]["catalogProducts"] == 1
