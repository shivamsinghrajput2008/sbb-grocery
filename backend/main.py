import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from backend.config import settings
from backend.database import Base, SessionLocal, engine
from backend.events import broadcaster
from backend.routers import admin, auth, catalog, customer, seller
from backend.seed import seed_database

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
FRONTEND_DIR.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="ZestBasket Grocery E-Commerce Platform",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS if settings.ALLOWED_ORIGINS != ["*"] else ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(catalog.router)
app.include_router(customer.router)
app.include_router(seller.router)
app.include_router(admin.router)

app.mount("/uploads", StaticFiles(directory=str(settings.UPLOAD_DIR)), name="uploads")
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/api/health")
def health_check():
    return {"status": "ok", "app": settings.APP_NAME, "env": settings.APP_ENV}


@app.get("/api/events/stream")
async def stream_events():
    if settings.IS_VERCEL:
        # On Vercel serverless, return immediately with retry hint to avoid function timeout
        async def vercel_generator():
            yield "retry: 5000\ndata: {\"type\": \"connected\"}\n\n"

        return StreamingResponse(vercel_generator(), media_type="text/event-stream")

    queue = broadcaster.subscribe()

    async def event_generator():
        try:
            yield "data: {\"type\": \"connected\"}\n\n"
            while True:
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=25.0)
                    yield f"data: {msg}\n\n"
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            broadcaster.unsubscribe(queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.get("/", include_in_schema=False)
def serve_customer_app():
    return FileResponse(FRONTEND_DIR / "customer.html")


@app.get("/seller", include_in_schema=False)
def serve_seller_app():
    return FileResponse(FRONTEND_DIR / "seller.html")


@app.get("/admin", include_in_schema=False)
def serve_admin_app():
    return FileResponse(FRONTEND_DIR / "admin.html")
