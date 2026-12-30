from collections import Counter
from app.repositories.recommendation_repository import RecommendationRepository
from app.services.product_client import ProductClient
from app.services.cache_service import CacheService


class RecommendationService:
    def __init__(self, repo: RecommendationRepository, products: ProductClient, cache: CacheService):
        self.repo = repo
        self.products = products
        self.cache = cache

    def _cache_key(self, name: str, *parts):
        safe = ":".join(str(p) for p in parts if p is not None and p != "")
        return f"{name}:{safe}" if safe else name

    def _refresh_cached_stock(self, cached):
        items = cached.get("items", []) if isinstance(cached, dict) else cached
        if not isinstance(items, list) or not items:
            return cached
        ids = [item.get("id") for item in items if isinstance(item, dict) and item.get("id")]
        fresh = {p["id"]: p for p in self.products.get_products_by_ids(ids)}
        for item in items:
            product = fresh.get(item.get("id"))
            if not product:
                continue
            for field in ("stock_quantity", "stockQuantity"):
                if field in product:
                    item[field] = product[field]
            if product.get("stock_unavailable") is not None:
                item["stock_unavailable"] = product["stock_unavailable"]
            elif "stock_unavailable" in item:
                del item["stock_unavailable"]
        return cached

    def _hydrate(self, ids: list[str], limit: int, exclude: set[str] | None = None):
        exclude = exclude or set()
        ordered = []
        seen = set()
        for pid in ids:
            if not pid or pid in seen or pid in exclude:
                continue
            seen.add(pid)
            ordered.append(pid)
            if len(ordered) >= limit:
                break
        return self.products.get_products_by_ids(ordered)

    def track_view(self, product_id: str, user_id: str | None, anonymous_id: str | None):
        if not product_id:
            return {"tracked": False}
        self.repo.record_view(product_id, user_id, anonymous_id)
        # keep catalog warm
        product = self.products.get_product(product_id)
        if product:
            self.repo.upsert_product(product)
        self.cache.delete_prefix("recently-viewed")
        self.cache.delete_prefix("personalized")
        return {"tracked": True}

    def recently_viewed(self, user_id: str | None, anonymous_id: str | None, limit: int = 10):
        key = self._cache_key("recently-viewed", user_id or "anon", anonymous_id or "", limit)
        cached = self.cache.get_json(key)
        if cached is not None:
            return self._refresh_cached_stock(cached)
        ids = self.repo.get_recently_viewed_product_ids(user_id, anonymous_id, limit)
        items = self._hydrate(ids, limit)
        self.cache.set_json(key, items)
        return items

    def frequently_bought_together(self, product_id: str, limit: int = 8):
        key = self._cache_key("fbt", product_id, limit)
        cached = self.cache.get_json(key)
        if cached is not None:
            return self._refresh_cached_stock(cached)
        rows = self.repo.get_frequently_bought_together(product_id, limit)
        ids = [r["product_id"] for r in rows]
        if not ids:
            # fallback: same category popular items
            category_id = self.repo.get_category_for_product(product_id)
            if category_id:
                ids = self.repo.get_products_by_category(category_id, product_id, limit)
        if not ids:
            ids = self.repo.get_popular_fallback(limit)
        items = self._hydrate(ids, limit, exclude={product_id})
        payload = {
            "productId": product_id,
            "items": items,
            "algorithm": "co-purchase-frequency" if rows else "category-or-popularity-fallback",
        }
        self.cache.set_json(key, payload)
        return payload

    def similar_products(self, product_id: str, limit: int = 8):
        key = self._cache_key("similar", product_id, limit)
        cached = self.cache.get_json(key)
        if cached is not None:
            return self._refresh_cached_stock(cached)
        score = Counter()
        reasons = {}

        # signal 1: co-purchased products
        for row in self.repo.get_frequently_bought_together(product_id, limit * 3):
            pid = row["product_id"]
            score[pid] += float(row.get("score") or 0) * 3
            reasons[pid] = "Bought together often"

        # signal 2: same category
        category_id = self.repo.get_category_for_product(product_id)
        if not category_id:
            p = self.products.get_product(product_id)
            if p:
                self.repo.upsert_product(p)
                cats = p.get("categoryIds") or []
                category_id = cats[0] if cats else None
        if category_id:
            for pid in self.repo.get_products_by_category(category_id, product_id, limit * 3):
                score[pid] += 2
                reasons.setdefault(pid, "Similar category")

        # signal 3: trending fallback
        if not score:
            for row in self.repo.get_trending(limit * 2):
                pid = row["product_id"]
                score[pid] += 1
                reasons.setdefault(pid, "Popular now")

        ranked = [pid for pid, _ in score.most_common(limit * 2)]
        items = self._hydrate(ranked, limit, exclude={product_id})
        # attach reason
        for item in items:
            item["reason"] = reasons.get(item["id"], "Recommended")
        payload = {
            "productId": product_id,
            "items": items,
            "algorithm": "hybrid-category-co-purchase-popularity",
        }
        self.cache.set_json(key, payload)
        return payload

    def trending(self, limit: int = 10, days: int = 30):
        key = self._cache_key("trending", days, limit)
        cached = self.cache.get_json(key)
        if cached is not None:
            return self._refresh_cached_stock(cached)
        rows = self.repo.get_trending(limit, days=days)
        ids = [r["product_id"] for r in rows]
        if not ids:
            ids = self.repo.get_popular_fallback(limit)
        items = self._hydrate(ids, limit)
        for item in items:
            metric = next((r for r in rows if r["product_id"] == item["id"]), None)
            if metric:
                item["recommendationMeta"] = {"unitsSold": int(metric.get("units") or 0), "orders": int(metric.get("orders") or 0)}
        payload = {"items": items, "windowDays": days, "algorithm": "sales-velocity"}
        self.cache.set_json(key, payload)
        return payload

    def best_sellers(self, limit: int = 10):
        key = self._cache_key("best-sellers", limit)
        cached = self.cache.get_json(key)
        if cached is not None:
            return self._refresh_cached_stock(cached)
        rows = self.repo.get_best_sellers(limit)
        ids = [r["product_id"] for r in rows]
        if not ids:
            ids = self.repo.get_popular_fallback(limit)
        items = self._hydrate(ids, limit)
        for item in items:
            metric = next((r for r in rows if r["product_id"] == item["id"]), None)
            if metric:
                item["recommendationMeta"] = {"unitsSold": int(metric.get("units") or 0), "orders": int(metric.get("orders") or 0)}
        payload = {"items": items, "algorithm": "all-time-purchase-volume"}
        self.cache.set_json(key, payload)
        return payload

    def personalized(self, user_id: str | None, limit: int = 10):
        if not user_id:
            trending = self.trending(limit=limit)
            return {"items": trending["items"], "algorithm": "trending-fallback-anonymous", "personalized": False}
        key = self._cache_key("personalized", user_id, limit)
        cached = self.cache.get_json(key)
        if cached is not None:
            return self._refresh_cached_stock(cached)

        purchased = self.repo.get_user_purchased_product_ids(user_id, limit=50)
        purchased_set = set(purchased)
        score = Counter()
        reasons = {}

        # signal 1: co-purchased from user's own purchases
        for row in self.repo.get_users_also_bought_for_user(user_id, limit * 3):
            pid = row["product_id"]
            score[pid] += float(row.get("score") or 0) * 3
            reasons[pid] = "Customers with similar purchases bought this"

        # signal 2: categories from purchased/recently viewed
        seed_ids = list(purchased[:10]) + self.repo.get_recently_viewed_product_ids(user_id, None, 10)
        seen_cat = set()
        for seed in seed_ids:
            cat = self.repo.get_category_for_product(seed)
            if not cat or cat in seen_cat:
                continue
            seen_cat.add(cat)
            for pid in self.repo.get_products_by_category(cat, None, limit):
                if pid in purchased_set:
                    continue
                score[pid] += 1.5
                reasons.setdefault(pid, "Based on your interests")

        # signal 3: trending fallback
        for row in self.repo.get_trending(limit * 2):
            pid = row["product_id"]
            if pid in purchased_set:
                continue
            score[pid] += 0.5
            reasons.setdefault(pid, "Trending now")

        ranked = [pid for pid, _ in score.most_common(limit * 2)]
        items = self._hydrate(ranked, limit, exclude=purchased_set)
        for item in items:
            item["reason"] = reasons.get(item["id"], "Recommended for you")
        payload = {
            "items": items,
            "algorithm": "hybrid-user-history-co-purchase-category-trending",
            "personalized": True,
        }
        self.cache.set_json(key, payload)
        return payload

    def admin_summary(self):
        stats = self.repo.stats()
        top = self.trending(limit=10, days=30)
        best = self.best_sellers(limit=10)
        stats["trending"] = top["items"]
        stats["bestSellers"] = best["items"]
        return stats
