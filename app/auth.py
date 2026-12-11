import base64
import hashlib
import hmac
import json
import os
import secrets
import smtplib
import time
from email.message import EmailMessage
from typing import Dict, Optional

from fastapi import Cookie, Depends, Header, HTTPException, status

SECRET_KEY = os.getenv("AUTH_SECRET_KEY", "asm-ai-stage2-secret-key-change-in-prod")
TOKEN_EXPIRE_SECONDS = int(os.getenv("TOKEN_EXPIRE_SECONDS", str(60 * 60 * 24 * 7)))  # 7 days
RESET_OTP_EXPIRE_SECONDS = 15 * 60  # 15 minutes


def hash_password(password: str, salt: Optional[str] = None) -> str:
    if salt is None:
        salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, expected_hex = stored_hash.split("$", 1)
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000)
    return hmac.compare_digest(dk.hex(), expected_hex)


def hash_otp(otp: str) -> str:
    return hashlib.sha256(f"{SECRET_KEY}:{otp}".encode("utf-8")).hexdigest()


def _b64_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_access_token(user: Dict[str, object]) -> str:
    payload = {
        "sub": int(user["user_id"]),
        "username": user["username"],
        "email": user["email"],
        "full_name": user["full_name"],
        "role": user["role"],
        "exp": int(time.time()) + TOKEN_EXPIRE_SECONDS,
    }
    header_b64 = _b64_encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode("utf-8"))
    payload_b64 = _b64_encode(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(SECRET_KEY.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64_encode(sig)}"


def decode_access_token(token: str) -> Optional[Dict[str, object]]:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        header_b64, payload_b64, sig_b64 = parts
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(SECRET_KEY.encode("utf-8"), signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(_b64_encode(expected_sig), sig_b64):
            return None
        payload = json.loads(_b64_decode(payload_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            return None
        return payload
    except Exception:
        return None


def send_reset_otp_email(email: str, full_name: str, otp: str) -> bool:
    """Send password reset OTP via SMTP if configured; otherwise return False (caller handles fallback)."""
    smtp_host = os.getenv("SMTP_HOST", "").strip()
    smtp_port = int(os.getenv("SMTP_PORT", "587"))
    smtp_user = os.getenv("SMTP_USER", "").strip()
    smtp_pass = os.getenv("SMTP_PASS", "").strip()
    smtp_from = os.getenv("SMTP_FROM", smtp_user or "noreply@ordersai.vn").strip()

    if not smtp_host or not smtp_user or not smtp_pass:
        return False

    msg = EmailMessage()
    msg["Subject"] = "Mã xác nhận đặt lại mật khẩu - Quản lý Đơn hàng AI"
    msg["From"] = smtp_from
    msg["To"] = email
    msg.set_content(
        f"Xin chào {full_name},\n\n"
        f"Mã OTP đặt lại mật khẩu của bạn là: {otp}\n"
        f"Mã có hiệu lực trong 15 phút.\n\n"
        f"Nếu bạn không yêu cầu đặt lại mật khẩu, vui lòng bỏ qua email này."
    )

    with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
        server.starttls()
        server.login(smtp_user, smtp_pass)
        server.send_message(msg)
    return True


def get_current_user(
    authorization: Optional[str] = Header(None),
    access_token: Optional[str] = Cookie(None),
    x_api_key: Optional[str] = Header(None),
) -> Dict[str, object]:
    require_key = os.getenv("REQUIRE_API_KEY", "false").lower() == "true"
    expected_key = os.getenv("API_KEY", "")
    if require_key and x_api_key and x_api_key == expected_key:
        return {
            "sub": 0,
            "username": "api_key_client",
            "email": "api@ordersai.vn",
            "full_name": "API Client",
            "role": "admin",
        }

    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    elif access_token:
        token = access_token.strip()

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Vui lòng đăng nhập để tiếp tục",
        )

    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phiên đăng nhập đã hết hạn hoặc không hợp lệ",
        )
    return payload
