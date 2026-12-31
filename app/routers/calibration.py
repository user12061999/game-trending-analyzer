"""Preview-first imports of user-supplied revenue calibration observations."""

from typing import Literal

from fastapi import APIRouter
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app.analytics import calibration

router = APIRouter()


class CalibrationScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    platform: Literal["mobile_appstore", "mobile_googleplay", "pc_steam"]
    country: str = Field(min_length=2, max_length=6)
    ranking_type: str = Field(min_length=3, max_length=30)


class CalibrationPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    csv_text: str = Field(min_length=1, max_length=calibration.MAX_CSV_CHARS)
    scope: CalibrationScope


class CalibrationImport(CalibrationPreview):
    preview_token: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirmed: StrictBool = False


@router.get("/api/calibration/import-template")
def calibration_import_template():
    return Response("\ufeff" + calibration.csv_template(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="revenue-calibration-template.csv"'})


@router.get("/api/calibration/readiness")
def calibration_readiness(platform: str = "mobile_appstore", country: str = "us", ranking_type: str = "top_grossing"):
    try:
        return calibration.scoped_readiness(dict(platform=platform, country=country, ranking_type=ranking_type))
    except ValueError as exc:
        return JSONResponse(status_code=400, content={"status": "error", "message": str(exc)})


@router.post("/api/calibration/import/preview")
def preview_calibration_import(payload: CalibrationPreview):
    try:
        return calibration.preview_csv(payload.csv_text, payload.scope.model_dump())
    except (ValueError, TypeError) as exc:
        return JSONResponse(status_code=400, content={"status": "error", "message": str(exc)})


@router.post("/api/calibration/import")
def commit_calibration_import(payload: CalibrationImport):
    try:
        result = calibration.import_csv(payload.csv_text, payload.scope.model_dump(), payload.preview_token, payload.confirmed)
    except (ValueError, TypeError) as exc:
        return JSONResponse(status_code=400, content={"status": "error", "message": str(exc)})
    return {"status": "success", **result}
