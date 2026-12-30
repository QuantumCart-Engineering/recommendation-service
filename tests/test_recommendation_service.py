from app.services.product_client import ProductClient
from app.services.recommendation_service import RecommendationService


class FakeCache:
    def __init__(self):
        self.store = {}

    def get_json(self, key):
        return self.store.get(key)

    def set_json(self, key, value, ttl=None):
        self.store[key] = value

    def delete_prefix(self, prefix):
        for k in list(self.store.keys()):
            if k.startswith(prefix):
                del self.store[k]


class FakeRepo:
    def __init__(self):
        self.views = []
        self.order_rows = []
        self.catalog = {
            "p1": {"product_id": "p1", "category_id": "c1"},
            "p2": {"product_id": "p2", "category_id": "c1"},
            "p3": {"product_id": "p3", "category_id": "c2"},
            "p4": {"product_id": "p4", "category_id": "c1"},
        }
        self._fbt = {
            "p1": [{"product_id": "p2", "score": 5, "qty": 7}, {"product_id": "p3", "score": 2, "qty": 2}],
        }
        self._trending = [{"product_id": "p3", "units": 10, "orders": 4, "buyers": 3}, {"product_id": "p2", "units": 5, "orders": 2, "buyers": 2}]
        self._best = [{"product_id": "p2", "units": 20, "orders": 8}, {"product_id": "p3", "units": 10, "orders": 4}]
        self._user_purchased = {"u1": ["p1"]}
        self._user_also = {"u1": [{"product_id": "p2", "score": 3}]}

    def record_view(self, product_id, user_id, anonymous_id):
        self.views.append((product_id, user_id, anonymous_id))

    def upsert_product(self, product):
        self.catalog[product["id"]] = {"product_id": product["id"], "category_id": (product.get("categoryIds") or [None])[0]}

    def get_recently_viewed_product_ids(self, user_id, anonymous_id, limit):
        if user_id == "u1":
            return ["p2", "p1"]
        if anonymous_id == "a1":
            return ["p3"]
        return []

    def get_user_purchased_product_ids(self, user_id, limit=50):
        return list(self._user_purchased.get(user_id, []))

    def get_frequently_bought_together(self, product_id, limit):
        return list(self._fbt.get(product_id, []))[:limit]

    def get_users_also_bought_for_user(self, user_id, limit):
        return list(self._user_also.get(user_id, []))[:limit]

    def get_trending(self, limit, days=30):
        return list(self._trending)[:limit]

    def get_best_sellers(self, limit):
        return list(self._best)[:limit]

    def get_category_for_product(self, product_id):
        row = self.catalog.get(product_id)
        return row.get("category_id") if row else None

    def get_products_by_category(self, category_id, exclude_product_id, limit):
        ids = [pid for pid, row in self.catalog.items() if row.get("category_id") == category_id and pid != exclude_product_id]
        return ids[:limit]

    def get_popular_fallback(self, limit):
        return ["p2", "p3", "p1"][:limit]

    def stats(self):
        return {"catalogProducts": 3, "orderHistoryRows": 5, "distinctPurchasedProducts": 2, "viewRows": 4, "distinctViewedProducts": 3, "topPurchased": []}


class FakeProductClient:
    def get_product(self, product_id):
        return {"id": product_id, "name": f"Product {product_id}", "status": "ACTIVE", "price": 10, "categoryIds": ["c1"], "images": []}

    def get_products_by_ids(self, ids):
        return [
            {"id": pid, "name": f"Product {pid}", "status": "ACTIVE", "price": 10, "categoryIds": ["c1"], "images": [], "primaryImageUrl": None}
            for pid in ids
        ]


def make_service():
    return RecommendationService(FakeRepo(), FakeProductClient(), FakeCache())


def test_frequently_bought_together_uses_co_purchase():
    svc = make_service()
    res = svc.frequently_bought_together("p1", limit=5)
    assert res["productId"] == "p1"
    assert [i["id"] for i in res["items"]] == ["p2", "p3"]
    assert res["algorithm"] == "co-purchase-frequency"


def test_similar_products_excludes_self_and_returns_reasons():
    svc = make_service()
    res = svc.similar_products("p1", limit=5)
    ids = [i["id"] for i in res["items"]]
    assert "p1" not in ids
    assert "p2" in ids
    assert all("reason" in i for i in res["items"])


def test_trending_returns_ranked_items():
    svc = make_service()
    res = svc.trending(limit=2)
    assert [i["id"] for i in res["items"]] == ["p3", "p2"]
    assert res["algorithm"] == "sales-velocity"


def test_best_sellers_returns_items():
    svc = make_service()
    res = svc.best_sellers(limit=2)
    assert [i["id"] for i in res["items"]] == ["p2", "p3"]


def test_personalized_for_user_excludes_purchased():
    svc = make_service()
    res = svc.personalized("u1", limit=5)
    ids = [i["id"] for i in res["items"]]
    assert "p1" not in ids
    assert "p2" in ids
    assert res["personalized"] is True


def test_personalized_anonymous_falls_back_to_trending():
    svc = make_service()
    res = svc.personalized(None, limit=2)
    assert res["personalized"] is False
    assert len(res["items"]) == 2


def test_recently_viewed_for_user():
    svc = make_service()
    items = svc.recently_viewed("u1", None, limit=10)
    assert [i["id"] for i in items] == ["p2", "p1"]


def test_track_view_records_and_warms_catalog():
    svc = make_service()
    res = svc.track_view("p9", "u1", "a1")
    assert res["tracked"] is True
    assert svc.repo.views == [("p9", "u1", "a1")]


def test_normalize_preserves_inventory_backed_stock_fields():
    client = ProductClient()
    product = client._normalize({
        "id": "p1",
        "name": "Product 1",
        "stock_quantity": 14,
        "stock_unavailable": None,
        "status": "ACTIVE",
        "categoryIds": [],
        "images": [],
    })
    assert product["stock_quantity"] == 14
    assert product["stockQuantity"] == 14
    assert "stock_unavailable" not in product

    unavailable = client._normalize({
        "id": "p2",
        "stock_quantity": 0,
        "stock_unavailable": True,
    })
    assert unavailable["stock_quantity"] == 0
    assert unavailable["stock_unavailable"] is True


def test_cached_recommendations_refresh_stock_without_changing_order():
    svc = make_service()
    first = svc.trending(limit=2)
    assert [i["id"] for i in first["items"]] == ["p3", "p2"]

    svc.products.get_products_by_ids = lambda ids: [
        {"id": "p3", "stock_quantity": 0, "stock_unavailable": None},
        {"id": "p2", "stock_quantity": 9},
    ]
    again = svc.trending(limit=2)
    assert [i["id"] for i in again["items"]] == ["p3", "p2"]
    assert again["items"][0]["stock_quantity"] == 0
    assert again["items"][1]["stock_quantity"] == 9
    assert "stock_unavailable" not in again["items"][0]
    assert again["algorithm"] == "sales-velocity"
