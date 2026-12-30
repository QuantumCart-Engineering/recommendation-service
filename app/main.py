import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes import router
from app.core.config import settings
from app.db.migrations import run_migrations
from app.repositories.recommendation_repository import RecommendationRepository
from app.services.cache_service import CacheService
from app.services.product_client import ProductClient
from app.services.recommendation_service import RecommendationService
from app.consumers.event_consumer import EventConsumer


@asynccontextmanager
async def lifespan(app: FastAPI):
    # allow tests to skip external startup side effects
    if os.getenv("RECOMMENDATION_SKIP_STARTUP") != "1":
        run_migrations()
        await app.state.event_consumer.start()
    try:
        yield
    finally:
        if os.getenv("RECOMMENDATION_SKIP_STARTUP") != "1":
            await app.state.event_consumer.stop()
        app.state.cache.close()


def create_app() -> FastAPI:
    app = FastAPI(title="QuantumCart Recommendation Service", version="1.0.0", lifespan=lifespan)

    origins = [o.strip() for o in settings.allowed_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    repo = RecommendationRepository()
    cache = CacheService()
    product_client = ProductClient()
    app.state.recommendation_service = RecommendationService(repo=repo, products=product_client, cache=cache)
    app.state.event_consumer = EventConsumer(repo=repo, cache=cache)
    app.state.cache = cache

    app.include_router(router)
    return app


app = create_app()
