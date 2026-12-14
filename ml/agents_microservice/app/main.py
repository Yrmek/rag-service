from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.api.endpoints import router
from app.logger import setup_logging, logger


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    logger.info("Agents microservice starting")
    yield
    logger.info("Agents microservice stopped")


app = FastAPI(
    title="Agents API",
    description="RAG microservice for university applicants",
    version="0.1.1",
    lifespan=lifespan,
)

app.include_router(router)
