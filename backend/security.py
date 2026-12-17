import hashlib
import hmac
import re
import secrets
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Deque, Dict, Optional, Tuple

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import get_db
from backend.models import Administrator, Customer, Seller

bearer_scheme = HTTPBearer(auto_error=False)

INDIAN_PHONE_RE = re.compile(r"^(?:\+91)?([6-9]\d{9})$")
PINCODE_RE = re.compile(r"^[1-9]\d{5}$")


def normalize_indian_phone(phone: str) -> str:
    cleaned = re.sub(r"[\s\-()]", "", phone.strip())
    match = INDIAN_PHONE_RE.match(cleaned)
    if not match:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Indian mobile number. Enter a 10-digit number starting with 6-9 (with or without +91).",
        )
    return f"+91{match.group(1)}"


def validate_pincode(pincode: str) -> str:
    cleaned = pincode.strip()
    if not PINCODE_RE.match(cleaned):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Indian PIN code. Must be 6 digits and cannot start with 0.",
        )
    return cleaned


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1)
    return f"scrypt${salt}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, salt, hex_digest = stored_hash.split("$", 2)
        if algo != "scrypt":
            return False
        derived = hashlib.scrypt(password.encode("utf-8"), salt=salt.encode("utf-8"), n=16384, r=8, p=1)
        return hmac.compare_digest(derived.hex(), hex_digest)
    except Exception:
        return False


def hash_otp(phone: str, otp: str) -> str:
    msg = f"{phone}:{otp}".encode("utf-8")
    return hmac.new(settings.JWT_SECRET_KEY.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def create_access_token(subject_id: int, role: str, extra: Optional[dict] = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(subject_id),
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES)).timestamp()),
    }
    if extra:
        payload.update(extra)
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired. Please login again.")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid authentication token.")


def _extract_payload(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> dict:
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    return decode_access_token(credentials.credentials)


def get_current_customer(
    payload: dict = Depends(_extract_payload),
    db: Session = Depends(get_db),
) -> Customer:
    if payload.get("role") != "customer":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Customer access required.")
    customer = db.query(Customer).filter(Customer.id == int(payload["sub"]), Customer.is_active.is_(True)).first()
    if not customer:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Customer account not found or inactive.")
    return customer


def get_optional_customer(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Optional[Customer]:
    if not credentials or credentials.scheme.lower() != "bearer":
        return None
    try:
        payload = decode_access_token(credentials.credentials)
        if payload.get("role") != "customer":
            return None
        return db.query(Customer).filter(Customer.id == int(payload["sub"]), Customer.is_active.is_(True)).first()
    except HTTPException:
        return None


def get_current_seller(
    payload: dict = Depends(_extract_payload),
    db: Session = Depends(get_db),
) -> Seller:
    if payload.get("role") != "seller":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Seller access required.")
    seller = db.query(Seller).filter(Seller.id == int(payload["sub"]), Seller.is_active.is_(True)).first()
    if not seller:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Seller account not found or inactive.")
    return seller


def get_approved_seller(seller: Seller = Depends(get_current_seller)) -> Seller:
    if seller.approval_status != "approved":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Seller account status is '{seller.approval_status}'. Admin approval required.",
        )
    return seller


def get_current_admin(
    payload: dict = Depends(_extract_payload),
    db: Session = Depends(get_db),
) -> Administrator:
    if payload.get("role") != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator access required.")
    admin = db.query(Administrator).filter(Administrator.id == int(payload["sub"]), Administrator.is_active.is_(True)).first()
    if not admin:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Administrator account not found or inactive.")
    return admin


def verify_razorpay_signature(razorpay_order_id: str, razorpay_payment_id: str, razorpay_signature: str, secret: str) -> bool:
    message = f"{razorpay_order_id}|{razorpay_payment_id}".encode("utf-8")
    expected = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, razorpay_signature)


class SlidingWindowRateLimiter:
    """In-memory rate limiter for OTP requests & sensitive endpoints."""

    def __init__(self) -> None:
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, key: str, max_requests: int, window_seconds: int) -> Tuple[bool, int]:
        now = time.monotonic()
        bucket = self._hits[key]
        cutoff = now - window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        if len(bucket) >= max_requests:
            retry_after = max(1, int(bucket[0] + window_seconds - now))
            return False, retry_after
        bucket.append(now)
        return True, 0


rate_limiter = SlidingWindowRateLimiter()
