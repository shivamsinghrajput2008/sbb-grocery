from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


# --- Auth Schemas ---
class SendOtpRequest(BaseModel):
    phone: str = Field(..., min_length=10, max_length=16)


class VerifyOtpRequest(BaseModel):
    phone: str = Field(..., min_length=10, max_length=16)
    otp: str = Field(..., min_length=6, max_length=6)


class FirebaseVerifyRequest(BaseModel):
    id_token: str = Field(..., min_length=20)


class SellerRegisterRequest(BaseModel):
    business_name: str = Field(..., min_length=2, max_length=160)
    owner_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., min_length=5, max_length=160)
    phone: str = Field(..., min_length=10, max_length=16)
    password: str = Field(..., min_length=6, max_length=128)
    gst_number: Optional[str] = None
    fssai_license: Optional[str] = None
    store_address: str = Field(..., min_length=5)
    city: str = Field(..., min_length=2, max_length=80)
    state: str = Field(..., min_length=2, max_length=80)
    pincode: str = Field(..., min_length=6, max_length=6)
    service_pincodes: Optional[List[str]] = None


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=4, max_length=160)
    password: str = Field(..., min_length=4, max_length=128)


# --- Customer Schemas ---
class CustomerProfileUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    email: Optional[str] = Field(None, max_length=160)


class AddressCreate(BaseModel):
    label: str = Field("Home", max_length=40)
    full_name: str = Field(..., min_length=2, max_length=120)
    phone: str = Field(..., min_length=10, max_length=16)
    address_line1: str = Field(..., min_length=4, max_length=255)
    address_line2: Optional[str] = Field(None, max_length=255)
    landmark: Optional[str] = Field(None, max_length=160)
    locality: str = Field(..., min_length=2, max_length=120)
    city: str = Field(..., min_length=2, max_length=80)
    state: str = Field(..., min_length=2, max_length=80)
    pincode: str = Field(..., min_length=6, max_length=6)
    is_default: bool = False


class CartItemAdd(BaseModel):
    product_id: int
    quantity: int = Field(1, ge=1, le=99)


class CartItemUpdate(BaseModel):
    quantity: int = Field(..., ge=0, le=99)


class CartSyncItem(BaseModel):
    product_id: int
    quantity: int = Field(..., ge=1, le=99)


class CartSyncRequest(BaseModel):
    items: List[CartSyncItem]


class CouponValidateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=40)
    subtotal: float = Field(..., ge=0)


class CheckoutCreateOrderRequest(BaseModel):
    address_id: int
    payment_method: str = Field(..., description="UPI | Debit Card | Credit Card | Net Banking | Cash on Delivery")
    coupon_code: Optional[str] = None
    delivery_note: Optional[str] = Field(None, max_length=255)


class VerifyPaymentRequest(BaseModel):
    order_id: int
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


class CancelOrderRequest(BaseModel):
    reason: Optional[str] = Field("Cancelled by customer", max_length=255)


# --- Seller Schemas ---
class ProductCreateRequest(BaseModel):
    category_id: int
    name: str = Field(..., min_length=2, max_length=200)
    description: str = Field(..., min_length=5)
    specifications: Optional[Dict[str, Any]] = None
    unit_label: str = Field(..., min_length=1, max_length=60)
    selling_price: float = Field(..., gt=0)
    original_price: float = Field(..., gt=0)
    stock_quantity: int = Field(..., ge=0)
    low_stock_threshold: int = Field(10, ge=0)
    is_available: bool = True
    is_active: bool = True
    is_featured: bool = False
    is_popular: bool = False
    is_daily_offer: bool = False
    is_recommended: bool = False
    image_urls: List[str] = Field(default_factory=list)


class ProductUpdateRequest(BaseModel):
    category_id: Optional[int] = None
    name: Optional[str] = Field(None, min_length=2, max_length=200)
    description: Optional[str] = Field(None, min_length=5)
    specifications: Optional[Dict[str, Any]] = None
    unit_label: Optional[str] = Field(None, min_length=1, max_length=60)
    selling_price: Optional[float] = Field(None, gt=0)
    original_price: Optional[float] = Field(None, gt=0)
    stock_quantity: Optional[int] = Field(None, ge=0)
    low_stock_threshold: Optional[int] = Field(None, ge=0)
    is_available: Optional[bool] = None
    is_active: Optional[bool] = None
    is_featured: Optional[bool] = None
    is_popular: Optional[bool] = None
    is_daily_offer: Optional[bool] = None
    is_recommended: Optional[bool] = None
    image_urls: Optional[List[str]] = None


class InventoryUpdateRequest(BaseModel):
    stock_quantity: Optional[int] = Field(None, ge=0)
    is_available: Optional[bool] = None


class ServiceAreaCreateRequest(BaseModel):
    pincode: str = Field(..., min_length=6, max_length=6)
    city: str = Field(..., min_length=2, max_length=80)
    locality: str = Field(..., min_length=2, max_length=120)


class SellerOrderStatusUpdate(BaseModel):
    status: str
    reason: Optional[str] = None


# --- Admin Schemas ---
class SellerApprovalRequest(BaseModel):
    approval_status: str = Field(..., description="approved | rejected | suspended | pending")
    rejection_reason: Optional[str] = None


class CategoryCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    description: Optional[str] = None
    icon_emoji: str = Field("🛒", max_length=16)
    display_order: int = 0
    is_active: bool = True


class ProductAdminStatusRequest(BaseModel):
    admin_approved: Optional[bool] = None
    is_active: Optional[bool] = None


class BannerCreateRequest(BaseModel):
    title: str = Field(..., min_length=3, max_length=160)
    subtitle: str = Field(..., min_length=3, max_length=255)
    badge_text: Optional[str] = None
    cta_text: str = "Shop Now"
    target_category_slug: Optional[str] = None
    bg_gradient: str = "from-emerald-600 to-teal-700"
    display_order: int = 0
    is_active: bool = True


class CouponCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=40)
    description: str = Field(..., min_length=3, max_length=255)
    discount_type: str = Field(..., description="percent | flat")
    discount_value: float = Field(..., gt=0)
    min_order_amount: float = Field(0, ge=0)
    max_discount: Optional[float] = None
    is_active: bool = True


class PlatformSettingUpdate(BaseModel):
    settings: Dict[str, str]
