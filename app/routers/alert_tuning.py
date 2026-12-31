"""Read-only historical threshold preview; channel credentials never leave this route."""

from datetime import date
from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from app.analytics.alert_tuning import preview_alert_tuning
from app.services.container import notifier

router = APIRouter()


@router.get('/api/alerts/tuning')
def alert_tuning(days: int = Query(14, ge=7, le=30), target_per_day: int = Query(3, ge=1, le=10),
                 end_date: Optional[date] = None):
    try:
        return preview_alert_tuning(notifier.get_config(), days, target_per_day, end_date)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
