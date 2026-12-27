from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="LedgerX", version="0.1.0", description="Financial transaction simulation. No real money.")

class HealthResponse(BaseModel):
    status: str
    service: str

@app.get("/health", response_model=HealthResponse, tags=["System"])
def health() -> HealthResponse:
    """Application liveness only. Database readiness arrives in Phase 2."""
    return HealthResponse(status="ok", service="LedgerX")
