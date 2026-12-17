import hmac
import secrets
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import get_db
from backend.events import broadcaster
from backend.models import (
    Administrator,
    Customer,
    Notification,
    OtpSession,
    Seller,
    SellerServiceArea,
    ShoppingCart,
)
from backend.schemas import (
    FirebaseVerifyRequest,
    LoginRequest,
    SellerRegisterRequest,
    SendOtpRequest,
    VerifyOtpRequest,
)
from backend.security import (
    create_access_token,
    hash_otp,
    hash_password,
    normalize_indian_phone,
    rate_limiter,
    validate_pincode,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

OTP_EXPIRY_SECONDS = 180
OTP_RESEND_COOLDOWN_SECONDS = 30
OTP_MAX_ATTEMPTS = 5


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


@router.get("/config")
def get_auth_config():
    return {
        "app_name": settings.APP_NAME,
        "app_env": settings.APP_ENV,
        "firebase_enabled": settings.firebase_configured,
        "firebase_api_key": settings.FIREBASE_WEB_API_KEY if settings.firebase_configured else None,
        "firebase_project_id": settings.FIREBASE_PROJECT_ID if settings.firebase_configured else None,
        "dev_otp_mode": (not settings.firebase_configured) and (not settings.is_production),
        "razorpay_enabled": settings.razorpay_configured,
        "razorpay_key_id": settings.RAZORPAY_KEY_ID if settings.razorpay_configured else None,
        "dev_payment_mode": (not settings.razorpay_configured) and (not settings.is_production),
    }


def _get_or_create_customer(db: Session, phone: str, firebase_uid: str | None = None) -> tuple[Customer, bool]:
    customer = db.query(Customer).filter(Customer.phone == phone).first()
    is_new = False
    if not customer:
        customer = Customer(phone=phone, firebase_uid=firebase_uid, is_active=True)
        db.add(customer)
        db.flush()
        db.add(ShoppingCart(customer_id=customer.id))
        is_new = True
    elif firebase_uid and not customer.firebase_uid:
        customer.firebase_uid = firebase_uid
    if not customer.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Your customer account is deactivated.")
    if not is_new and not customer.cart:
        db.add(ShoppingCart(customer_id=customer.id))
    db.commit()
    db.refresh(customer)
    return customer, is_new


@router.post("/customer/send-otp")
def send_customer_otp(payload: SendOtpRequest, request: Request, db: Session = Depends(get_db)):
    phone = normalize_indian_phone(payload.phone)
    client_ip = request.client.host if request.client else "unknown"

    allowed_ip, retry_ip = rate_limiter.check(f"otp:ip:{client_ip}", max_requests=20, window_seconds=600)
    if not allowed_ip:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many OTP requests from this device. Try again in {retry_ip}s.",
        )

    allowed_phone, retry_phone = rate_limiter.check(f"otp:phone:{phone}", max_requests=5, window_seconds=600)
    if not allowed_phone:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many OTP requests for {phone}. Try again in {retry_phone}s.",
        )

    if settings.firebase_configured:
        return {
            "mode": "firebase",
            "phone": phone,
            "message": "Use Firebase Phone Auth SDK on client to send SMS OTP, then verify ID token.",
        }

    if settings.is_production:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SMS OTP provider is not configured in production. Set FIREBASE_WEB_API_KEY.",
        )

    # Check resend cooldown
    now = datetime.now(timezone.utc)
    latest = (
        db.query(OtpSession)
        .filter(OtpSession.phone == phone, OtpSession.verified.is_(False))
        .order_by(OtpSession.id.desc())
        .first()
    )
    if latest:
        elapsed = (now - _as_utc(latest.last_sent_at)).total_seconds()
        if elapsed < OTP_RESEND_COOLDOWN_SECONDS:
            wait_sec = int(OTP_RESEND_COOLDOWN_SECONDS - elapsed) + 1
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Please wait {wait_sec}s before requesting a new OTP.",
            )

    otp_code = f"{secrets.randbelow(900000) + 100000}"
    session = OtpSession(
        phone=phone,
        otp_hash=hash_otp(phone, otp_code),
        expires_at=now + timedelta(seconds=OTP_EXPIRY_SECONDS),
        attempts=0,
        verified=False,
        last_sent_at=now,
    )
    db.add(session)
    db.commit()

    return {
        "mode": "dev_testing_only",
        "phone": phone,
        "cooldown_seconds": OTP_RESEND_COOLDOWN_SECONDS,
        "expires_in_seconds": OTP_EXPIRY_SECONDS,
        "dev_otp": otp_code,
        "message": f"[DEV TESTING MODE] OTP generated for {phone}. Use {otp_code} (expires in 3 mins).",
    }


@router.post("/customer/verify-otp")
def verify_customer_otp(payload: VerifyOtpRequest, db: Session = Depends(get_db)):
    if settings.is_production and not settings.firebase_configured:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="OTP provider not configured.")

    phone = normalize_indian_phone(payload.phone)
    otp = payload.otp.strip()
    if not otp.isdigit() or len(otp) != 6:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="OTP must be a 6-digit number.")

    session = (
        db.query(OtpSession)
        .filter(OtpSession.phone == phone, OtpSession.verified.is_(False))
        .order_by(OtpSession.id.desc())
        .first()
    )
    if not session:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No active OTP found. Please request an OTP.")

    now = datetime.now(timezone.utc)
    if now > _as_utc(session.expires_at):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="OTP has expired. Please request a new OTP.")

    if session.attempts >= OTP_MAX_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Maximum OTP attempts exceeded. Please request a new OTP.",
        )

    expected_hash = hash_otp(phone, otp)
    if not hmac.compare_digest(session.otp_hash, expected_hash):
        session.attempts += 1
        db.commit()
        remaining = max(0, OTP_MAX_ATTEMPTS - session.attempts)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid OTP. {remaining} attempt(s) remaining.",
        )

    session.verified = True
    db.commit()

    customer, is_new = _get_or_create_customer(db, phone)
    token = create_access_token(customer.id, "customer", {"phone": customer.phone})
    return {
        "access_token": token,
        "token_type": "bearer",
        "is_new_customer": is_new,
        "customer": {
            "id": customer.id,
            "phone": customer.phone,
            "name": customer.name,
            "email": customer.email,
        },
    }


@router.post("/customer/firebase-verify")
def verify_firebase_id_token(payload: FirebaseVerifyRequest, db: Session = Depends(get_db)):
    if not settings.firebase_configured:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Firebase Phone Auth is not configured.")

    url = f"https://identitytoolkit.googleapis.com/v1/accounts:lookup?key={settings.FIREBASE_WEB_API_KEY}"
    try:
        resp = httpx.post(url, json={"idToken": payload.id_token}, timeout=10.0)
        resp.raise_for_status()
        data = resp.json()
        users = data.get("users", [])
        if not users:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Firebase ID token.")
        fb_user = users[0]
        raw_phone = fb_user.get("phoneNumber")
        if not raw_phone:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Firebase account has no phone number.")
        phone = normalize_indian_phone(raw_phone)
        customer, is_new = _get_or_create_customer(db, phone, firebase_uid=fb_user.get("localId"))
        token = create_access_token(customer.id, "customer", {"phone": customer.phone})
        return {
            "access_token": token,
            "token_type": "bearer",
            "is_new_customer": is_new,
            "customer": {
                "id": customer.id,
                "phone": customer.phone,
                "name": customer.name,
                "email": customer.email,
            },
        }
    except httpx.HTTPError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Firebase token verification failed.")


@router.post("/seller/register", status_code=status.HTTP_201_CREATED)
def register_seller(payload: SellerRegisterRequest, db: Session = Depends(get_db)):
    phone = normalize_indian_phone(payload.phone)
    pincode = validate_pincode(payload.pincode)
    email = payload.email.strip().lower()

    if db.query(Seller).filter(Seller.email == email).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A seller with this email already exists.")
    if db.query(Seller).filter(Seller.phone == phone).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A seller with this phone already exists.")

    seller = Seller(
        business_name=payload.business_name.strip(),
        owner_name=payload.owner_name.strip(),
        email=email,
        phone=phone,
        password_hash=hash_password(payload.password),
        gst_number=payload.gst_number,
        fssai_license=payload.fssai_license,
        store_address=payload.store_address.strip(),
        city=payload.city.strip(),
        state=payload.state.strip(),
        pincode=pincode,
        approval_status="pending",
        is_active=True,
    )
    db.add(seller)
    db.flush()

    pins = set(payload.service_pincodes or [])
    pins.add(pincode)
    for pin in pins:
        valid_pin = validate_pincode(pin)
        db.add(
            SellerServiceArea(
                seller_id=seller.id,
                pincode=valid_pin,
                city=seller.city,
                locality=f"{seller.city} ({valid_pin})",
                is_active=True,
            )
        )

    # Notify Super Admin
    admin = db.query(Administrator).first()
    if admin:
        db.add(
            Notification(
                recipient_role="admin",
                recipient_id=admin.id,
                title="New Seller Registration",
                message=f"{seller.business_name} ({seller.city} - {seller.pincode}) registered and awaits approval.",
                event_type="seller_registered",
            )
        )

    db.commit()
    db.refresh(seller)
    broadcaster.publish("seller_registered", {"seller_id": seller.id, "business_name": seller.business_name})

    return {
        "message": "Seller registration submitted. An administrator must approve your account before listing products.",
        "seller": {
            "id": seller.id,
            "business_name": seller.business_name,
            "email": seller.email,
            "approval_status": seller.approval_status,
        },
    }


@router.post("/seller/login")
def login_seller(payload: LoginRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    seller = db.query(Seller).filter(Seller.email == email).first()
    if not seller or not verify_password(payload.password, seller.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    if not seller.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Seller account is deactivated.")

    token = create_access_token(seller.id, "seller", {"email": seller.email})
    return {
        "access_token": token,
        "token_type": "bearer",
        "seller": {
            "id": seller.id,
            "business_name": seller.business_name,
            "owner_name": seller.owner_name,
            "email": seller.email,
            "phone": seller.phone,
            "city": seller.city,
            "pincode": seller.pincode,
            "approval_status": seller.approval_status,
            "rejection_reason": seller.rejection_reason,
        },
    }


@router.post("/admin/login")
def login_admin(payload: LoginRequest, db: Session = Depends(get_db)):
    email = payload.email.strip().lower()
    admin = db.query(Administrator).filter(Administrator.email == email).first()
    if not admin or not verify_password(payload.password, admin.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid administrator credentials.")
    if not admin.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator account is inactive.")

    token = create_access_token(admin.id, "admin", {"email": admin.email, "admin_role": admin.role})
    return {
        "access_token": token,
        "token_type": "bearer",
        "admin": {
            "id": admin.id,
            "name": admin.name,
            "email": admin.email,
            "role": admin.role,
        },
    }
