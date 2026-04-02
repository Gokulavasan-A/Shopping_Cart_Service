# ApiService/otp_service.py  — TextBelt OTP (open-source SMS gateway)
from __future__ import annotations
import logging, random, re, string
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import requests as http
from Config.app_config import settings

logger = logging.getLogger(__name__)

OTP_TTL_SECONDS      = 300
RESEND_COOLDOWN_SECS = 60
MAX_SEND_ATTEMPTS    = 3
MAX_VERIFY_ATTEMPTS  = 5


@dataclass
class OTPRecord:
    otp:             str
    phone:           str
    order_id:        int
    expires_at:      datetime
    send_count:      int  = 0
    verify_attempts: int  = 0
    verified:        bool = False
    last_sent_at:    datetime = field(default_factory=datetime.utcnow)
    textbelt_msg_id: str  = ""


_STORE: dict[int, OTPRecord] = {}


class OTPError(Exception):
    def __init__(self, message: str, code: str = "OTP_ERROR"):
        super().__init__(message)
        self.code = code


def _make_otp() -> str:
    return "".join(random.choices(string.digits, k=6))


def normalise_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw)
    if digits.startswith("91") and len(digits) == 12:
        return f"+{digits}"
    if len(digits) == 10:
        return f"+91{digits}"
    if digits.startswith("0") and len(digits) == 11:
        return f"+91{digits[1:]}"
    raise ValueError(f"Cannot normalise phone number '{raw}'.")


def _mask(e164: str) -> str:
    if len(e164) < 6:
        return e164
    return e164[:5] + "X" * (len(e164) - 8) + e164[-3:]


def _expired(r: OTPRecord) -> bool:
    return datetime.utcnow() > r.expires_at


def _secs_since(dt: datetime) -> float:
    return (datetime.utcnow() - dt).total_seconds()


def _send_sms(phone: str, otp: str, order_id: int) -> str:
    """
    POST to TextBelt (open-source SMS gateway).
    Free key  = "textbelt" (1 SMS/day)
    Paid keys = https://textbelt.com
    Self-host = https://github.com/typpo/textbelt
    """
    message = (
        f"Your Shopkart OTP for Order #{order_id} is {otp}. "
        f"Valid for 5 minutes. Do not share this with anyone."
    )
    url = f"{settings.textbelt_base_url.rstrip('/')}/text"
    try:
        resp = http.post(url, data={"phone": phone, "message": message,
                                    "key": settings.textbelt_api_key}, timeout=10)
        resp.raise_for_status()
        data = resp.json()
    except http.exceptions.RequestException as e:
        raise RuntimeError(f"TextBelt network error: {e}") from e

    if not data.get("success"):
        err = str(data.get("error", "unknown"))
        quota = data.get("quotaRemaining", "?")

        # Dev fallback:
        # TextBelt free key blocks some countries. In that case, keep checkout
        # testable by logging OTP to server console instead of failing hard.
        free_key = settings.textbelt_api_key.strip().lower() == "textbelt"
        country_blocked = "free sms are disabled for this country" in err.lower()
        if free_key and country_blocked:
            logger.warning(
                "[OTP][DEV_FALLBACK] SMS blocked by TextBelt free tier. "
                "Using console OTP for order=%s phone=%s otp=%s",
                order_id, _mask(phone), otp
            )
            return "DEV-CONSOLE"

        raise RuntimeError(
            f"TextBelt rejected SMS: {err} (quota remaining: {quota}). "
            "Free tier allows 1 SMS/day. Set TEXTBELT_API_KEY in Config/.env."
        )
    msg_id = str(data.get("textId", ""))
    logger.info("[OTP] Sent  order=%s  phone=%s  textId=%s", order_id, _mask(phone), msg_id)
    return msg_id


def generate_and_send_otp(order_id: int, raw_phone: str) -> dict:
    phone    = normalise_phone(raw_phone)
    now      = datetime.utcnow()
    existing = _STORE.get(order_id)

    if existing and not _expired(existing):
        elapsed = _secs_since(existing.last_sent_at)
        if elapsed < RESEND_COOLDOWN_SECS:
            wait = int(RESEND_COOLDOWN_SECS - elapsed)
            raise OTPError(f"Please wait {wait}s before requesting a new OTP.", code="COOLDOWN")
        if existing.send_count >= MAX_SEND_ATTEMPTS:
            raise OTPError("Maximum OTP send attempts reached. Wait 5 minutes.", code="MAX_SENDS")

    otp        = _make_otp()
    send_count = (existing.send_count + 1) if existing and not _expired(existing) else 1
    record     = OTPRecord(otp=otp, phone=phone, order_id=order_id,
                           expires_at=now + timedelta(seconds=OTP_TTL_SECONDS),
                           send_count=send_count, last_sent_at=now)
    _STORE[order_id] = record

    try:
        record.textbelt_msg_id = _send_sms(phone, otp, order_id)
    except Exception as exc:
        del _STORE[order_id]
        raise RuntimeError(f"Failed to send OTP SMS: {exc}") from exc

    is_dev_console = record.textbelt_msg_id == "DEV-CONSOLE"
    if is_dev_console:
        print(f"[DEV OTP] order_id={order_id} otp={otp}")

    return {
        "sent_to":            _mask(phone),
        "resend_after_secs":  RESEND_COOLDOWN_SECS,
        "expires_in_secs":    OTP_TTL_SECONDS,
        "attempts_remaining": MAX_SEND_ATTEMPTS - send_count,
        "delivery_mode":      "dev_console" if is_dev_console else "sms",
        "debug_otp":          otp if is_dev_console else None,
        "msg_id":             record.textbelt_msg_id or "",
    }


def verify_otp(order_id: int, otp_input: str) -> bool:
    record = _STORE.get(order_id)
    if not record:
        raise OTPError("No OTP found. Please request a new one.", code="NOT_FOUND")
    if _expired(record):
        del _STORE[order_id]
        raise OTPError("OTP has expired. Please request a new one.", code="EXPIRED")
    if record.verified:
        raise OTPError("This OTP has already been used.", code="ALREADY_VERIFIED")
    if record.verify_attempts >= MAX_VERIFY_ATTEMPTS:
        del _STORE[order_id]
        raise OTPError("Too many incorrect attempts. Request a new OTP.", code="LOCKED")

    record.verify_attempts += 1
    remaining = MAX_VERIFY_ATTEMPTS - record.verify_attempts

    if record.otp != otp_input.strip():
        raise OTPError(
            f"Incorrect OTP. {remaining} attempt{'s' if remaining != 1 else ''} remaining.",
            code="WRONG_OTP",
        )
    record.verified = True
    logger.info("[OTP] Verified  order=%s  phone=%s", order_id, _mask(record.phone))
    return True


def get_otp_status(order_id: int) -> dict | None:
    record = _STORE.get(order_id)
    if not record or _expired(record):
        return None
    now = datetime.utcnow()
    return {
        "sent_to":                   _mask(record.phone),
        "expires_in_secs":           max(0, int((record.expires_at - now).total_seconds())),
        "resend_in_secs":            max(0, int(RESEND_COOLDOWN_SECS - _secs_since(record.last_sent_at))),
        "verify_attempts_remaining": max(0, MAX_VERIFY_ATTEMPTS - record.verify_attempts),
        "send_attempts_remaining":   max(0, MAX_SEND_ATTEMPTS   - record.send_count),
        "verified":                  record.verified,
    }
