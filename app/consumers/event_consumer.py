import asyncio
import json
import aio_pika
from app.core.config import settings
from app.repositories.recommendation_repository import RecommendationRepository
from app.services.cache_service import CacheService


class EventConsumer:
    def __init__(self, repo: RecommendationRepository, cache: CacheService):
        self.repo = repo
        self.cache = cache
        self._conn = None
        self._channel = None
        self._task = None
        self._stopping = False

    async def start(self):
        if not settings.rabbitmq_url:
            print("RABBITMQ_URL not configured; recommendation consumer disabled")
            return
        self._stopping = False
        self._task = asyncio.create_task(self._run())

    async def stop(self):
        self._stopping = True
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except Exception:
                pass
        try:
            if self._channel:
                await self._channel.close()
        except Exception:
            pass
        try:
            if self._conn:
                await self._conn.close()
        except Exception:
            pass

    async def _run(self):
        while not self._stopping:
            try:
                await self._consume_once()
            except asyncio.CancelledError:
                return
            except Exception as e:
                print(f"Recommendation consumer error: {e}")
                await asyncio.sleep(5)

    async def _consume_once(self):
        self._conn = await aio_pika.connect_robust(settings.rabbitmq_url)
        self._channel = await self._conn.channel()
        await self._channel.set_qos(prefetch_count=10)
        exchange = await self._channel.declare_exchange(settings.rabbitmq_exchange, aio_pika.ExchangeType.TOPIC, durable=True)

        retry_exchange = await self._channel.declare_exchange("quantumcart.recommendations.retry", aio_pika.ExchangeType.DIRECT, durable=True)
        dead_exchange = await self._channel.declare_exchange("quantumcart.recommendations.dead", aio_pika.ExchangeType.DIRECT, durable=True)

        queue = await self._channel.declare_queue(settings.rabbitmq_queue, durable=True)
        retry_queue = await self._channel.declare_queue(
            "quantumcart.recommendations.retry",
            durable=True,
            arguments={
                "x-message-ttl": settings.rabbitmq_retry_delay_ms,
                "x-dead-letter-exchange": settings.rabbitmq_exchange,
                "x-dead-letter-routing-key": "recommendation.retry",
            },
        )
        dead_queue = await self._channel.declare_queue("quantumcart.recommendations.dead", durable=True)

        await queue.bind(exchange, routing_key="OrderConfirmed")
        await queue.bind(exchange, routing_key="OrderPlaced")
        await queue.bind(exchange, routing_key="ProductCreated")
        await queue.bind(exchange, routing_key="product.created")
        await queue.bind(exchange, routing_key="inventory.adjusted")
        await queue.bind(exchange, routing_key="inventory.reserved")
        await queue.bind(exchange, routing_key="inventory.confirmed")
        await queue.bind(exchange, routing_key="inventory.released")
        await queue.bind(exchange, routing_key="recommendation.retry")
        await retry_queue.bind(retry_exchange, routing_key="recommendation.retry")
        await dead_queue.bind(dead_exchange, routing_key="recommendation.dead")

        async with queue.iterator() as it:
            async for message in it:
                if self._stopping:
                    break
                await self._handle_message(message, retry_exchange, dead_exchange)

    async def _handle_message(self, message: aio_pika.IncomingMessage, retry_exchange, dead_exchange):
        async with message.process(requeue=False, ignore_processed=True):
            event_type = (message.type or message.routing_key or "").strip()
            event_id = (message.message_id or "").strip()
            try:
                payload = json.loads(message.body.decode("utf-8"))
            except Exception:
                payload = {}
            try:
                await self._dispatch(event_type, payload)
            except Exception as e:
                headers = dict(message.headers or {})
                attempt = int(headers.get("x-reco-attempt", 0))
                body = message.body
                props = dict(
                    content_type="application/json",
                    message_id=event_id or None,
                    type=event_type or None,
                    delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
                    headers={**headers, "x-reco-attempt": attempt + 1, "x-reco-error": str(e)[:500]},
                )
                if attempt < settings.rabbitmq_max_retries:
                    await retry_exchange.publish(aio_pika.Message(body=body, **props), routing_key="recommendation.retry")
                else:
                    await dead_exchange.publish(aio_pika.Message(body=body, **props), routing_key="recommendation.dead")
                return

    async def _dispatch(self, event_type: str, payload: dict):
        if event_type in {"ProductCreated", "product.created"}:
            product_id = payload.get("productId") or payload.get("id")
            if product_id:
                self.repo.upsert_product({
                    "id": product_id,
                    "name": payload.get("name"),
                    "sku": payload.get("sku"),
                    "slug": payload.get("slug"),
                    "price": payload.get("price"),
                    "status": "ACTIVE",
                    "categoryId": payload.get("categoryId"),
                })
                self.cache.delete_prefix("trending")
                self.cache.delete_prefix("best-sellers")
            return

        if event_type in {"OrderPlaced", "OrderConfirmed"}:
            order_id = payload.get("orderId")
            user_id = payload.get("userId")
            items = payload.get("items") or []
            if not order_id or not isinstance(items, list):
                return
            for item in items:
                product_id = item.get("productId")
                if not product_id:
                    continue
                self.repo.record_order_item(
                    order_id=str(order_id),
                    user_id=str(user_id) if user_id else None,
                    product_id=str(product_id),
                    quantity=int(item.get("quantity") or 1),
                    unit_price=float(item.get("unitPrice") or 0),
                )
                # upsert minimal catalog snapshot
                self.repo.upsert_product({
                    "id": product_id,
                    "name": item.get("productName") or "Product",
                    "sku": item.get("sku"),
                    "price": item.get("unitPrice") or 0,
                    "status": "ACTIVE",
                })
            self.cache.delete_prefix("trending")
            self.cache.delete_prefix("best-sellers")
            self.cache.delete_prefix("personalized")
            self.cache.delete_prefix("similar")
            self.cache.delete_prefix("fbt")
            return
        if event_type in {
            "inventory.adjusted",
            "inventory.reserved",
            "inventory.confirmed",
            "inventory.released",
        }:
            self.cache.delete_prefix("trending")
            self.cache.delete_prefix("best-sellers")
            self.cache.delete_prefix("personalized")
            self.cache.delete_prefix("recently-viewed")
            self.cache.delete_prefix("similar")
            self.cache.delete_prefix("fbt")
            return
        # ignore other events
