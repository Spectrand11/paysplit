from fastapi import APIRouter

from app.routers.auth import router as auth_router
from app.routers.beneficiaries import router as beneficiaries_router
from app.routers.health import router as health_router
from app.routers.split_rules import router as split_rules_router
from app.routers.wallets import router as wallets_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(wallets_router)
api_router.include_router(beneficiaries_router)
api_router.include_router(split_rules_router)
