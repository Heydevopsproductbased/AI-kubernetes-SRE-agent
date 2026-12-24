from fastapi import FastAPI

from backend.api.routes import router

app = FastAPI(
    title="AI-kubernetes-SRE-agent",
    description="Read-only Kubernetes pod diagnosis.",
    version="0.2.0",
)

app.include_router(router)
