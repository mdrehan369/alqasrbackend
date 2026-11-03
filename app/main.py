from contextlib import asynccontextmanager

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.core.settings import get_settings
from app.cron.delete_non_assigned import delete_non_assigned_images_cron

from .api.admin.v1.router import api_router as admin_api_router
from .api.v1.router import api_router
from .core.exception_handlers import register_exception_handlers

settings = get_settings()
scheduler = AsyncIOScheduler()


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Schedule job: runs every day at 02:00 AM UTC
    scheduler.add_job(
        delete_non_assigned_images_cron,
        trigger=CronTrigger(hour=2, minute=0),
        id="cleanup_expired_tokens",
        replace_existing=True,
    )

    scheduler.start()
    yield
    scheduler.shutdown(wait=False)


app = FastAPI(
    title=settings.app_name,
    description=(
        "Backend API for the Al Qasr e-commerce store, selling perfumes and aatr. "
        "Provides public storefront endpoints for browsing products and "
        "categories, plus admin endpoints for managing the catalogue."
    ),
    version=settings.app_version,
    openapi_tags=[
        {
            "name": "Storefront - Product",
            "description": "Public endpoints for browsing active products.",
        },
        {
            "name": "Storefront - Category",
            "description": "Public endpoints for browsing categories.",
        },
        {
            "name": "Auth",
            "description": "Admin authentication and current-user lookup.",
        },
        {
            "name": "Category",
            "description": "Create, list, update and delete product categories.",
        },
        {
            "name": "Product",
            "description": "Create and manage products with variants and images.",
        },
        {
            "name": "Image",
            "description": "Upload images to the ImageKit-backed image pool.",
        },
        {
            "name": "Stats",
            "description": "Dashboard statistics for the admin panel.",
        },
        {
            "name": "Health",
            "description": "Liveness and readiness probes for the service.",
        },
    ],
)
origins = [
    "http://localhost",
    "http://localhost:3000",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
register_exception_handlers(app)

app.include_router(admin_api_router, prefix="/api")
app.include_router(health_router, prefix="/api")
app.include_router(api_router, prefix="/api")
