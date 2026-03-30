import asyncio

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from telegram_core.services.telegram_auth import AuthError


router = APIRouter(tags=["web"])


def render_form(request: Request, template_name: str, **context: object) -> HTMLResponse:
    templates = request.app.state.templates
    return templates.TemplateResponse(request, template_name, {**context})


@router.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    return RedirectResponse(url="/login", status_code=302)


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request) -> HTMLResponse:
    return render_form(request, "login/page.html")


@router.post("/login/start", response_class=HTMLResponse)
async def start_login(request: Request, phone: str = Form(...), name: str = Form(default="")) -> HTMLResponse:
    service = request.app.state.auth_service
    try:
        payload = await service.start_login(phone.strip())
        return render_form(
            request,
            "partials/otp_form.html",
            name=name.strip(),
            phone=phone.strip(),
            phone_code_hash=payload["data"]["phone_code_hash"],
        )
    except AuthError as exc:
        return render_form(request, "partials/error_alert.html", message=exc.message, data=exc.data)


@router.post("/login/otp", response_class=HTMLResponse)
async def verify_otp(
    request: Request,
    phone: str = Form(...),
    name: str = Form(default=""),
    phone_code_hash: str = Form(...),
    otp_code: str = Form(...),
) -> HTMLResponse:
    service = request.app.state.auth_service
    try:
        payload = await service.verify_otp(phone.strip(), otp_code.strip(), phone_code_hash.strip())
        if payload["status"] == "ask_password":
            return render_form(request, "partials/password_form.html", name=name.strip(), phone=phone.strip())
        return render_form(
            request,
            "partials/confirm_state.html",
            name=name.strip(),
            phone=phone.strip(),
            message=payload["message"],
        )
    except AuthError as exc:
        if exc.data.get("error_code") == "PHONE_CODE_INVALID":
            return render_form(
                request,
                "partials/otp_form.html",
                name=name.strip(),
                phone=phone.strip(),
                phone_code_hash=phone_code_hash.strip(),
                message=f"Kode OTP salah. Sisa percobaan: {exc.data.get('attempts_left', 0)}/{exc.data.get('max_attempts', 5)}",
                attempts_left=exc.data.get("attempts_left", 0),
                attempts_used=exc.data.get("attempts_used", 0),
                max_attempts=exc.data.get("max_attempts", 5),
            )
        if exc.data.get("error_code") == "OTP_ATTEMPTS_EXCEEDED":
            try:
                restart_payload = await service.start_login(phone.strip())
                return render_form(
                    request,
                    "partials/otp_form.html",
                    name=name.strip(),
                    phone=phone.strip(),
                    phone_code_hash=restart_payload["data"]["phone_code_hash"],
                    message="Terlalu banyak OTP salah. Kode OTP baru sudah dikirim, silakan masukkan kode yang baru.",
                    attempts_left=restart_payload.get("data", {}).get("max_attempts", 5),
                    attempts_used=0,
                    max_attempts=5,
                )
            except AuthError as restart_exc:
                return render_form(request, "partials/error_alert.html", message=restart_exc.message, data=restart_exc.data)
        return render_form(request, "partials/error_alert.html", message=exc.message, data=exc.data)


@router.post("/login/password", response_class=HTMLResponse)
async def verify_password(
    request: Request,
    phone: str = Form(...),
    name: str = Form(default=""),
    password: str = Form(...),
) -> HTMLResponse:
    service = request.app.state.auth_service
    try:
        payload = await service.verify_password(phone.strip(), password)
        return render_form(
            request,
            "partials/confirm_state.html",
            name=name.strip(),
            phone=phone.strip(),
            message=payload["message"],
        )
    except AuthError as exc:
        return render_form(request, "partials/error_alert.html", message=exc.message, data=exc.data)


@router.post("/login/confirm", response_class=HTMLResponse)
async def confirm_login(
    request: Request,
    phone: str = Form(...),
    name: str = Form(default=""),
    message: str = Form(default="Login berhasil"),
) -> HTMLResponse:
    await asyncio.sleep(1.6)
    return render_form(
        request,
        "partials/success_state.html",
        name=name.strip(),
        phone=phone.strip(),
        message=message,
    )
