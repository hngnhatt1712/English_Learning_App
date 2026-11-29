"""Authenticated Sprint 7 Progress draft (contract 7.9)."""
from fastapi import APIRouter

from app.core.dependencies import CurrentUser, ProgressServiceDep
from app.core.schemas import ApiResponse, ok
from app.schemas.progress import ProgressDto

router = APIRouter(prefix="/progress", tags=["Progress"])


@router.get(
    "", response_model=ApiResponse[ProgressDto], summary="Get the current user's learning progress",
    responses={
        401: {"model": ApiResponse[None], "description": "unauthorized"},
        500: {"model": ApiResponse[None], "description": "internal-error"},
    },
)
def get_progress(user: CurrentUser, service: ProgressServiceDep) -> dict[str, object]:
    return ok(service.get_progress(user))
