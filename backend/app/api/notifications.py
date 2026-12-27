"""Authenticated notification settings and device registration (contract 7.10)."""
from fastapi import APIRouter

from app.core.dependencies import CurrentUser, DbSession
from app.core.schemas import ApiResponse, ok
from app.schemas.notification import (
    DeviceTokenRequest,
    NotificationSettingsDto,
    NotificationSettingsUpdateRequest,
)
from app.services import device_token_service, notification_settings_service

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get(
    "/settings",
    response_model=ApiResponse[NotificationSettingsDto],
    summary="Get the current user's notification settings",
    responses={401: {"model": ApiResponse[None], "description": "unauthorized"}},
)
def get_settings(user: CurrentUser, db: DbSession) -> dict:
    return ok(notification_settings_service.get_settings(db, user.id))


@router.put(
    "/settings",
    response_model=ApiResponse[NotificationSettingsDto],
    summary="Replace all three notification settings for the current user",
    responses={
        401: {"model": ApiResponse[None], "description": "unauthorized"},
        422: {"model": ApiResponse[None], "description": "validation-error"},
    },
)
def replace_settings(payload: NotificationSettingsUpdateRequest, user: CurrentUser, db: DbSession) -> dict:
    return ok(notification_settings_service.replace_settings(db, user.id, payload))


@router.post(
    "/device-token",
    response_model=ApiResponse[None],
    summary="Register or transfer an Android device token to the current user",
    responses={
        401: {"model": ApiResponse[None], "description": "unauthorized"},
        422: {"model": ApiResponse[None], "description": "validation-error"},
    },
)
def register_device_token(payload: DeviceTokenRequest, user: CurrentUser, db: DbSession) -> dict:
    device_token_service.register_device_token(db, user.id, payload)
    return ok(None)
