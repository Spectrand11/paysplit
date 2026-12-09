from fastapi import APIRouter

from app.routers.auth import router as auth_router
from app.routers.beneficiaries import router as beneficiaries_router
from app.routers.beneficiary_transfers import (
    router as beneficiary_transfers_router,
)
from app.routers.health import router as health_router
from app.routers.provider_salary_payments import (
    router as provider_salary_payments_router,
)
from app.routers.salary_accounts import router as salary_accounts_router
from app.routers.salary_payments import router as salary_payments_router
from app.routers.split_executions import router as split_executions_router
from app.routers.split_rules import router as split_rules_router
from app.routers.wallets import router as wallets_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(wallets_router)
api_router.include_router(beneficiaries_router)
api_router.include_router(split_rules_router)
api_router.include_router(salary_accounts_router)
api_router.include_router(provider_salary_payments_router)
api_router.include_router(salary_payments_router)
api_router.include_router(split_executions_router)
api_router.include_router(beneficiary_transfers_router)
