"""Configure the FastAPI application and register its API routes."""
from fastapi.middleware.cors import CORSMiddleware

import os  # let us interact with env variables

from dotenv import load_dotenv
from fastapi import FastAPI
from sqlalchemy import create_engine, text

from backend.app.api.analytics import router as analytics_router
from backend.app.api.events import router as events_router
from backend.app.api.map import router as map_router
from backend.app.api.verification import router as verification_router
from backend.app.api.imd_warnings import router as imd_warnings_router

from contextlib import asynccontextmanager

from backend.app.api.alerts import router as alerts_router
from backend.app.api.air_quality import router as air_quality_router
from backend.app.services.ingestion_scheduler import (
    start_ingestion_scheduler,
    stop_ingestion_scheduler,
)

import logging

# Show ingestion job summaries in the Uvicorn console.
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# Load local environment values before creating the database engine.
load_dotenv()

from Chatbot.backend.router import router as chatbot_router

DATABASE_URL = os.getenv("DATABASE_URL")

# Share one pooled engine so every route reuses managed database connections.
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True #checks Is this connection still alive? if not create a new one
)

@asynccontextmanager
async def lifespan(app):
    start_ingestion_scheduler()
    try:
        yield
    finally:
        stop_ingestion_scheduler()

app = FastAPI( lifespan=lifespan,
    title="LLUVIA API",
    description="AI-powered Weather Intelligence, Verification & Analytics",
    version="0.1.0"
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Keep each feature's endpoints in its own router for clearer API ownership.
# Add all the endpoints defined by the Events router to this FastAPI application
app.include_router(events_router)
app.include_router(analytics_router)
app.include_router(map_router)
app.include_router(verification_router)
app.include_router(imd_warnings_router)
app.include_router(alerts_router)
app.include_router(air_quality_router)
app.include_router(chatbot_router)

@app.get("/") #Decorator
# Provide a lightweight endpoint for confirming that the API is running.
def root():
    return {
        "project": "LLUVIA",
        "status": "running"
    }


@app.get("/health/db")
def database_health():
    # Use a simple query to verify both connectivity and query execution.
    with engine.connect() as connection: #with: connection will be closed automatically after the block
        result = connection.execute(text("SELECT 1"))
        return {
            "database": "connected",
            "result": result.scalar()
        }