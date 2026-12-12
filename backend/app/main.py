from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import vacancies
from app.config import settings

app = FastAPI(title="Job Watcher")
app.add_middleware(
    CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"]
)
app.include_router(vacancies.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
