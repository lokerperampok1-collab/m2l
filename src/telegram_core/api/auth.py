from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field

from telegram_core.services.telegram_auth import AuthError


router = APIRouter(prefix="/api", tags=["auth"])


class ApiResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    status: str
    message: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)


class LoginStartRequest(BaseModel):
    phone: str = Field(min_length=5)


class VerifyOtpRequest(BaseModel):
    phone: str = Field(min_length=5)
    otp_code: str = Field(min_length=1)
    phone_code_hash: str = Field(min_length=1)


class Verify2FARequest(BaseModel):
    phone: str = Field(min_length=5)
    password: str = Field(min_length=1)


def build_response(payload: dict[str, Any]) -> ApiResponse:
    return ApiResponse(**payload)


@router.post("/login/start", response_model=ApiResponse)
async def login_start(payload: LoginStartRequest, request: Request) -> ApiResponse:
    service = request.app.state.auth_service
    try:
        return build_response(await service.start_login(payload.phone.strip()))
    except AuthError as exc:
        return ApiResponse(status=exc.status, message=exc.message, data=exc.data)


@router.post("/login/verify-otp", response_model=ApiResponse)
async def verify_otp(payload: VerifyOtpRequest, request: Request) -> ApiResponse:
    service = request.app.state.auth_service
    try:
        return build_response(
            await service.verify_otp(
                phone=payload.phone.strip(),
                otp_code=payload.otp_code.strip(),
                phone_code_hash=payload.phone_code_hash.strip(),
            )
        )
    except AuthError as exc:
        return ApiResponse(status=exc.status, message=exc.message, data=exc.data)


@router.post("/login/verify-2fa", response_model=ApiResponse)
async def verify_2fa(payload: Verify2FARequest, request: Request) -> ApiResponse:
    service = request.app.state.auth_service
    try:
        return build_response(await service.verify_password(payload.phone.strip(), payload.password))
    except AuthError as exc:
        return ApiResponse(status=exc.status, message=exc.message, data=exc.data)
