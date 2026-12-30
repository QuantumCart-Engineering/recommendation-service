from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import BaseModel, Field
from typing import Optional

from app.core.auth import resolve_authenticated_user_id

router = APIRouter()


def get_service(request: Request):
    return request.app.state.recommendation_service


class TrackViewBody(BaseModel):
    productId: str = Field(min_length=1)
    anonymousId: Optional[str] = None


@router.get("/health")
def health():
    return {
        "success": True,
        "message": "Recommendation Service is healthy",
        "data": {"service": "recommendation-service", "status": "UP"},
    }


@router.get("/api/v1/recommendations/personalized")
def personalized(request: Request, limit: int = Query(10, ge=1, le=50), user_id: Optional[str] = Depends(resolve_authenticated_user_id)):
    svc = get_service(request)
    data = svc.personalized(user_id=user_id, limit=limit)
    return {"success": True, "data": data}


@router.get("/api/v1/recommendations/me/personalized")
def personalized_me(request: Request, limit: int = Query(10, ge=1, le=50), user_id: Optional[str] = Depends(resolve_authenticated_user_id)):
    svc = get_service(request)
    data = svc.personalized(user_id=user_id, limit=limit)
    return {"success": True, "data": data}


@router.get("/api/v1/recommendations/similar/{product_id}")
def similar(product_id: str, request: Request, limit: int = Query(8, ge=1, le=50)):
    svc = get_service(request)
    data = svc.similar_products(product_id=product_id, limit=limit)
    return {"success": True, "data": data}


@router.get("/api/v1/recommendations/frequently-bought-together/{product_id}")
def fbt(product_id: str, request: Request, limit: int = Query(8, ge=1, le=50)):
    svc = get_service(request)
    data = svc.frequently_bought_together(product_id=product_id, limit=limit)
    return {"success": True, "data": data}


@router.get("/api/v1/recommendations/trending")
def trending(request: Request, limit: int = Query(10, ge=1, le=50), days: int = Query(30, ge=1, le=365)):
    svc = get_service(request)
    data = svc.trending(limit=limit, days=days)
    return {"success": True, "data": data}


@router.get("/api/v1/recommendations/best-sellers")
def best_sellers(request: Request, limit: int = Query(10, ge=1, le=50)):
    svc = get_service(request)
    data = svc.best_sellers(limit=limit)
    return {"success": True, "data": data}


@router.get("/api/v1/recommendations/recently-viewed")
def recently_viewed(
    request: Request,
    limit: int = Query(10, ge=1, le=50),
    anonymousId: Optional[str] = Query(default=None),
    x_anonymous_id: Optional[str] = Header(default=None, alias="x-anonymous-id"),
    user_id: Optional[str] = Depends(resolve_authenticated_user_id),
):
    svc = get_service(request)
    anon = anonymousId or x_anonymous_id
    items = svc.recently_viewed(user_id=user_id, anonymous_id=anon, limit=limit)
    return {"success": True, "data": {"items": items}}


@router.get("/api/v1/recommendations/me/recently-viewed")
def recently_viewed_me(
    request: Request,
    limit: int = Query(10, ge=1, le=50),
    anonymousId: Optional[str] = Query(default=None),
    x_anonymous_id: Optional[str] = Header(default=None, alias="x-anonymous-id"),
    user_id: Optional[str] = Depends(resolve_authenticated_user_id),
):
    svc = get_service(request)
    anon = anonymousId or x_anonymous_id
    items = svc.recently_viewed(user_id=user_id, anonymous_id=anon, limit=limit)
    return {"success": True, "data": {"items": items}}


@router.post("/api/v1/recommendations/track-view")
def track_view(
    body: TrackViewBody,
    request: Request,
    x_anonymous_id: Optional[str] = Header(default=None, alias="x-anonymous-id"),
    user_id: Optional[str] = Depends(resolve_authenticated_user_id),
):
    svc = get_service(request)
    anon = body.anonymousId or x_anonymous_id
    result = svc.track_view(product_id=body.productId, user_id=user_id, anonymous_id=anon)
    return {"success": True, "data": result}


@router.post("/api/v1/recommendations/me/track-view")
def track_view_me(
    body: TrackViewBody,
    request: Request,
    x_anonymous_id: Optional[str] = Header(default=None, alias="x-anonymous-id"),
    user_id: Optional[str] = Depends(resolve_authenticated_user_id),
):
    svc = get_service(request)
    anon = body.anonymousId or x_anonymous_id
    result = svc.track_view(product_id=body.productId, user_id=user_id, anonymous_id=anon)
    return {"success": True, "data": result}


@router.get("/api/v1/recommendations/admin/summary")
def admin_summary(request: Request):
    svc = get_service(request)
    data = svc.admin_summary()
    return {"success": True, "data": data}
