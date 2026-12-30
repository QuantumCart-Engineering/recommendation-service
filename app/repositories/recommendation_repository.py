from app.db.mysql import db_cursor


class RecommendationRepository:
    def upsert_product(self, product: dict):
        with db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO product_catalog (product_id, name, sku, slug, price, status, category_id, image_url)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                ON DUPLICATE KEY UPDATE
                  name=VALUES(name),
                  sku=VALUES(sku),
                  slug=VALUES(slug),
                  price=VALUES(price),
                  status=VALUES(status),
                  category_id=COALESCE(VALUES(category_id), category_id),
                  image_url=COALESCE(VALUES(image_url), image_url)
                """,
                (
                    str(product.get("id") or product.get("productId")),
                    product.get("name") or "Unknown",
                    product.get("sku"),
                    product.get("slug"),
                    float(product.get("price") or 0),
                    product.get("status") or "ACTIVE",
                    (product.get("categoryIds") or [None])[0] if isinstance(product.get("categoryIds"), list) else product.get("categoryId"),
                    product.get("primaryImageUrl") or product.get("imageUrl"),
                ),
            )

    def record_view(self, product_id: str, user_id: str | None, anonymous_id: str | None):
        uid = str(user_id).strip() if user_id and str(user_id).strip() else None
        anon = str(anonymous_id).strip() if anonymous_id and str(anonymous_id).strip() else None
        with db_cursor() as cur:
            if uid and anon:
                cur.execute(
                    "SELECT id, product_id, viewed_at FROM product_views WHERE anonymous_id=%s AND user_id IS NULL",
                    (anon,),
                )
                for guest in cur.fetchall():
                    cur.execute(
                        "SELECT id, viewed_at FROM product_views WHERE user_id=%s AND product_id=%s LIMIT 1",
                        (uid, guest["product_id"]),
                    )
                    existing = cur.fetchone()
                    if existing:
                        cur.execute(
                            "UPDATE product_views SET viewed_at=GREATEST(viewed_at, %s) WHERE id=%s",
                            (guest["viewed_at"], existing["id"]),
                        )
                        cur.execute("DELETE FROM product_views WHERE id=%s", (guest["id"],))
                    else:
                        cur.execute(
                            "UPDATE product_views SET user_id=%s, anonymous_id=NULL WHERE id=%s",
                            (uid, guest["id"]),
                        )
            if uid:
                cur.execute(
                    "SELECT id FROM product_views WHERE user_id=%s AND product_id=%s LIMIT 1",
                    (uid, product_id),
                )
            else:
                cur.execute(
                    "SELECT id FROM product_views WHERE user_id IS NULL AND anonymous_id=%s AND product_id=%s LIMIT 1",
                    (anon, product_id),
                )
            existing = cur.fetchone()
            if existing:
                cur.execute(
                    "UPDATE product_views SET viewed_at=CURRENT_TIMESTAMP WHERE id=%s",
                    (existing["id"],),
                )
            else:
                cur.execute(
                    "INSERT INTO product_views (user_id, anonymous_id, product_id) VALUES (%s, %s, %s)",
                    (uid, None if uid else anon, product_id),
                )

    def record_order_item(self, order_id: str, user_id: str | None, product_id: str, quantity: int, unit_price: float, purchased_at=None):
        with db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO order_history (order_id, user_id, product_id, quantity, unit_price, purchased_at)
                VALUES (%s,%s,%s,%s,%s, COALESCE(%s, CURRENT_TIMESTAMP))
                ON DUPLICATE KEY UPDATE
                  quantity=VALUES(quantity),
                  unit_price=VALUES(unit_price),
                  user_id=COALESCE(VALUES(user_id), user_id)
                """,
                (order_id, user_id, product_id, int(quantity or 1), float(unit_price or 0), purchased_at),
            )

    def get_recently_viewed_product_ids(self, user_id: str | None, anonymous_id: str | None, limit: int):
        with db_cursor() as cur:
            if user_id:
                cur.execute(
                    """
                    SELECT product_id, MAX(viewed_at) AS last_viewed
                    FROM product_views
                    WHERE user_id=%s
                    GROUP BY product_id
                    ORDER BY last_viewed DESC
                    LIMIT %s
                    """,
                    (user_id, limit),
                )
            elif anonymous_id:
                cur.execute(
                    """
                    SELECT product_id, MAX(viewed_at) AS last_viewed
                    FROM product_views
                    WHERE anonymous_id=%s AND user_id IS NULL
                    GROUP BY product_id
                    ORDER BY last_viewed DESC
                    LIMIT %s
                    """,
                    (anonymous_id, limit),
                )
            else:
                return []
            return [row["product_id"] for row in cur.fetchall()]

    def get_user_purchased_product_ids(self, user_id: str, limit: int = 50):
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT product_id, MAX(purchased_at) AS last_purchase
                FROM order_history
                WHERE user_id=%s
                GROUP BY product_id
                ORDER BY last_purchase DESC
                LIMIT %s
                """,
                (user_id, limit),
            )
            return [row["product_id"] for row in cur.fetchall()]

    def get_frequently_bought_together(self, product_id: str, limit: int):
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT oi2.product_id, COUNT(*) AS score, SUM(oi2.quantity) AS qty
                FROM order_history oi1
                JOIN order_history oi2
                  ON oi1.order_id = oi2.order_id
                 AND oi1.product_id <> oi2.product_id
                WHERE oi1.product_id = %s
                GROUP BY oi2.product_id
                ORDER BY score DESC, qty DESC
                LIMIT %s
                """,
                (product_id, limit),
            )
            return cur.fetchall()

    def get_users_also_bought_for_user(self, user_id: str, limit: int):
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT oi2.product_id, COUNT(*) AS score
                FROM order_history oi1
                JOIN order_history oi2 ON oi1.order_id = oi2.order_id AND oi1.product_id <> oi2.product_id
                WHERE oi1.user_id = %s
                  AND oi2.product_id NOT IN (SELECT product_id FROM order_history WHERE user_id = %s)
                GROUP BY oi2.product_id
                ORDER BY score DESC
                LIMIT %s
                """,
                (user_id, user_id, limit),
            )
            return cur.fetchall()

    def get_trending(self, limit: int, days: int = 30):
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT product_id,
                       SUM(quantity) AS units,
                       COUNT(DISTINCT order_id) AS orders,
                       COUNT(DISTINCT user_id) AS buyers
                FROM order_history
                WHERE purchased_at >= DATE_SUB(NOW(), INTERVAL %s DAY)
                GROUP BY product_id
                ORDER BY units DESC, orders DESC, buyers DESC
                LIMIT %s
                """,
                (days, limit),
            )
            return cur.fetchall()

    def get_best_sellers(self, limit: int):
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT product_id,
                       SUM(quantity) AS units,
                       COUNT(DISTINCT order_id) AS orders
                FROM order_history
                GROUP BY product_id
                ORDER BY units DESC, orders DESC
                LIMIT %s
                """,
                (limit,),
            )
            return cur.fetchall()

    def get_category_for_product(self, product_id: str):
        with db_cursor() as cur:
            cur.execute("SELECT category_id FROM product_catalog WHERE product_id=%s LIMIT 1", (product_id,))
            row = cur.fetchone()
            return row["category_id"] if row and row.get("category_id") else None

    def get_products_by_category(self, category_id: str, exclude_product_id: str | None, limit: int):
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT product_id FROM product_catalog
                WHERE category_id=%s AND status='ACTIVE' AND (%s IS NULL OR product_id <> %s)
                ORDER BY updated_at DESC
                LIMIT %s
                """,
                (category_id, exclude_product_id, exclude_product_id, limit),
            )
            return [r["product_id"] for r in cur.fetchall()]

    def get_popular_fallback(self, limit: int):
        # fallback: most viewed, then catalog recency
        with db_cursor() as cur:
            cur.execute(
                """
                SELECT product_id, COUNT(*) AS views
                FROM product_views
                GROUP BY product_id
                ORDER BY views DESC
                LIMIT %s
                """,
                (limit,),
            )
            rows = cur.fetchall()
            if rows:
                return [r["product_id"] for r in rows]
            cur.execute("SELECT product_id FROM product_catalog WHERE status='ACTIVE' ORDER BY updated_at DESC LIMIT %s", (limit,))
            return [r["product_id"] for r in cur.fetchall()]

    def stats(self):
        with db_cursor() as cur:
            stats = {}
            for name, sql in {
                "catalogProducts": "SELECT COUNT(*) AS c FROM product_catalog",
                "orderHistoryRows": "SELECT COUNT(*) AS c FROM order_history",
                "distinctPurchasedProducts": "SELECT COUNT(DISTINCT product_id) AS c FROM order_history",
                "viewRows": "SELECT COUNT(*) AS c FROM product_views",
                "distinctViewedProducts": "SELECT COUNT(DISTINCT product_id) AS c FROM product_views",
            }.items():
                cur.execute(sql)
                row = cur.fetchone()
                stats[name] = int(row["c"]) if row else 0
            cur.execute(
                """
                SELECT product_id, SUM(quantity) AS units
                FROM order_history
                GROUP BY product_id
                ORDER BY units DESC
                LIMIT 10
                """
            )
            stats["topPurchased"] = cur.fetchall()
            return stats
