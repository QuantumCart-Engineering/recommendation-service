import httpx
from app.core.config import settings


class ProductClient:
    def __init__(self, base_url: str | None = None):
        self.base_url = (base_url or settings.product_service_url).rstrip("/")

    def get_product(self, product_id: str):
        try:
            r = httpx.get(f"{self.base_url}/api/v1/products/{product_id}", timeout=5.0)
            if r.status_code != 200:
                return None
            body = r.json()
            return body.get("data")
        except Exception:
            return None

    def list_products(self, limit: int = 100, category_id: str | None = None):
        params = {"limit": limit}
        if category_id:
            params["categoryId"] = category_id
        try:
            r = httpx.get(f"{self.base_url}/api/v1/products", params=params, timeout=8.0)
            if r.status_code != 200:
                return []
            body = r.json()
            return body.get("data") or []
        except Exception:
            return []

    def get_products_by_ids(self, ids: list[str]):
        # Product service has no batch endpoint; fetch individually but cap.
        result = []
        seen = set()
        for pid in ids:
            if not pid or pid in seen:
                continue
            seen.add(pid)
            product = self.get_product(pid)
            if product and str(product.get("status", "ACTIVE")).upper() == "ACTIVE":
                result.append(self._normalize(product))
        return result

    def _normalize(self, p: dict):
        images = p.get("images") or []
        primary = None
        for img in images:
            if img.get("isPrimary"):
                primary = img
                break
        if primary is None and images:
            primary = sorted(images, key=lambda img: img.get("position") or 0)[0]
        stock_quantity = (
            p.get("stock_quantity") if p.get("stock_quantity") is not None else p.get("stockQuantity")
        )
        result = {
            "id": p.get("id"),
            "name": p.get("name"),
            "slug": p.get("slug"),
            "description": p.get("description"),
            "price": float(p.get("price") or 0),
            "sku": p.get("sku"),
            "stock_quantity": stock_quantity,
            "stockQuantity": stock_quantity,
            "status": p.get("status"),
            "categoryIds": p.get("categoryIds") or [],
            "images": images,
            "primaryImageUrl": (primary or {}).get("url") or (primary or {}).get("imageUrl"),
        }
        if p.get("stock_unavailable") is not None:
            result["stock_unavailable"] = p["stock_unavailable"]
        return result
