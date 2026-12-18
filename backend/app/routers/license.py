from typing import Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.services.license_service import (
    activate_license,
    deactivate_license,
    get_active_license_status,
)

router = APIRouter(prefix="/api/license", tags=["license"])


class ActivateLicenseRequest(BaseModel):
    license_key: str
    customer: Optional[str] = ""


@router.get("/status")
def license_status():
    return get_active_license_status()


@router.post("/activate")
def license_activate(payload: ActivateLicenseRequest):
    res = activate_license(payload.license_key, customer=payload.customer or "")
    if not res.get("valid"):
        raise HTTPException(status_code=400, detail=res.get("error") or "Invalid license key.")
    return res


@router.post("/deactivate")
def license_deactivate():
    return deactivate_license()
