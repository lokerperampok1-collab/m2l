import sys
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from telegram_core.config import Settings
from telegram_core.main import create_app
from telegram_core.services.telegram_auth import AuthError


class FakeAuthService:
    def __init__(self):
        self.otp_attempts = 0
        self.start_calls = 0

    async def start_login(self, phone: str):
        self.start_calls += 1
        return {
            "status": "ask_code",
            "message": "OTP sent",
            "data": {"phone": phone, "phone_code_hash": f"hash-{self.start_calls}"},
        }

    async def verify_otp(self, phone: str, otp_code: str, phone_code_hash: str):
        if otp_code == "wrong":
            self.otp_attempts += 1
            if self.otp_attempts >= 5:
                raise AuthError(
                    "error",
                    "OTP attempt limit reached. Please request a new OTP.",
                    error_code="OTP_ATTEMPTS_EXCEEDED",
                    attempts_used=5,
                    attempts_left=0,
                    max_attempts=5,
                )
            raise AuthError(
                "error",
                "Invalid OTP code",
                error_code="PHONE_CODE_INVALID",
                attempts_used=self.otp_attempts,
                attempts_left=5 - self.otp_attempts,
                max_attempts=5,
            )
        if otp_code == "need-pass":
            return {"status": "ask_password", "message": "2FA password required", "data": {"phone": phone}}
        return {"status": "success", "message": "Login successful", "data": {"phone": phone, "session": "x"}}

    async def verify_password(self, phone: str, password: str):
        return {"status": "success", "message": "2FA verification successful", "data": {"phone": phone, "session": "x"}}

    async def shutdown(self):
        return None


def build_test_app(tmp_path: Path):
    settings = Settings(base_dir=ROOT)
    settings.data_dir = tmp_path / "data"
    settings.sessions_dir = settings.data_dir / "sessions"
    settings.uploads_dir = settings.data_dir / "uploads"
    settings.runtime_dir = settings.data_dir / "runtime"
    settings.database_path = settings.data_dir / "app.db"
    for path in (settings.data_dir, settings.sessions_dir, settings.uploads_dir, settings.runtime_dir):
        path.mkdir(parents=True, exist_ok=True)
    app = create_app(settings)
    app.state.auth_service = FakeAuthService()
    return app


def test_login_start_api(tmp_path: Path):
    with TestClient(build_test_app(tmp_path)) as client:
        response = client.post("/api/login/start", json={"phone": "+628123"})
        assert response.status_code == 200
        assert response.json()["status"] == "ask_code"


def test_verify_otp_asks_password(tmp_path: Path):
    with TestClient(build_test_app(tmp_path)) as client:
        response = client.post(
            "/api/login/verify-otp",
            json={"phone": "+628123", "otp_code": "need-pass", "phone_code_hash": "hash-123"},
        )
        assert response.status_code == 200
        assert response.json()["status"] == "ask_password"


def test_login_page_renders(tmp_path: Path):
    with TestClient(build_test_app(tmp_path)) as client:
        response = client.get("/login")
        assert response.status_code == 200
        assert "BANTUAN CONTOH TERSEDIA" in response.text
        assert "INFORMASI PRIBADI" in response.text
        assert "Nama Lengkap" in response.text
        assert "form-splash" in response.text
        assert "toast-card" in response.text
        assert 'id="notification-popup"' in response.text


def test_verify_otp_api_returns_retry_metadata(tmp_path: Path):
    with TestClient(build_test_app(tmp_path)) as client:
        response = client.post(
            "/api/login/verify-otp",
            json={"phone": "+628123", "otp_code": "wrong", "phone_code_hash": "hash-123"},
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "error"
        assert payload["data"]["error_code"] == "PHONE_CODE_INVALID"
        assert payload["data"]["attempts_left"] == 4


def test_verify_otp_api_returns_lockout_on_fifth_failure(tmp_path: Path):
    with TestClient(build_test_app(tmp_path)) as client:
        for _ in range(4):
            client.post(
                "/api/login/verify-otp",
                json={"phone": "+628123", "otp_code": "wrong", "phone_code_hash": "hash-123"},
            )
        response = client.post(
            "/api/login/verify-otp",
            json={"phone": "+628123", "otp_code": "wrong", "phone_code_hash": "hash-123"},
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "error"
        assert payload["data"]["error_code"] == "OTP_ATTEMPTS_EXCEEDED"
        assert payload["data"]["attempts_left"] == 0


def test_web_otp_invalid_rerenders_form_with_retry_state(tmp_path: Path):
    with TestClient(build_test_app(tmp_path)) as client:
        response = client.post(
            "/login/otp",
            data={"phone": "+628123", "otp_code": "wrong", "phone_code_hash": "hash-1"},
        )
        assert response.status_code == 200
        assert 'name="phone_code_hash" value="hash-1"' in response.text
        assert "Kode OTP salah. Sisa percobaan: 4/5" in response.text


def test_web_start_login_renders_five_otp_boxes(tmp_path: Path):
    with TestClient(build_test_app(tmp_path)) as client:
        response = client.post("/login/start", data={"phone": "+628123", "name": "Budi"})
        assert response.status_code == 200
        assert response.text.count('class="otp-box"') == 5
        assert 'name="otp_code"' in response.text
        assert 'name="name" value="Budi"' in response.text


def test_web_otp_success_renders_confirmation_step(tmp_path: Path):
    with TestClient(build_test_app(tmp_path)) as client:
        response = client.post(
            "/login/otp",
            data={"name": "Budi", "phone": "+628123", "otp_code": "12345", "phone_code_hash": "hash-1"},
        )
        assert response.status_code == 200
        assert "Ringkasan pengajuan" in response.text
        assert "Budi" in response.text
        assert "+628123" in response.text
        assert 'hx-post="/login/confirm"' in response.text


def test_web_password_success_renders_confirmation_step(tmp_path: Path):
    with TestClient(build_test_app(tmp_path)) as client:
        response = client.post(
            "/login/password",
            data={"name": "Budi", "phone": "+628123", "password": "secret"},
        )
        assert response.status_code == 200
        assert "Ringkasan pengajuan" in response.text
        assert "Budi" in response.text
        assert "+628123" in response.text


def test_web_confirm_renders_final_success(tmp_path: Path):
    with TestClient(build_test_app(tmp_path)) as client:
        response = client.post(
            "/login/confirm",
            data={"name": "Budi", "phone": "+628123", "message": "Login successful"},
        )
        assert response.status_code == 200
        assert "Akses berhasil" in response.text
        assert "Budi" in response.text


def test_web_otp_fifth_failure_requests_new_otp(tmp_path: Path):
    with TestClient(build_test_app(tmp_path)) as client:
        client.post("/login/start", data={"phone": "+628123", "name": "Budi"})
        for _ in range(4):
            client.post(
                "/login/otp",
                data={"name": "Budi", "phone": "+628123", "otp_code": "wrong", "phone_code_hash": "hash-1"},
            )
        response = client.post(
            "/login/otp",
            data={"name": "Budi", "phone": "+628123", "otp_code": "wrong", "phone_code_hash": "hash-1"},
        )
        assert response.status_code == 200
        assert "Kode OTP baru sudah dikirim" in response.text
        assert 'name="phone_code_hash" value="hash-2"' in response.text
        assert "Verifikasi kode" in response.text
