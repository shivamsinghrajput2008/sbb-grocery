import hashlib
import hmac
import secrets
from datetime import datetime, timezone
from typing import List, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import update
from sqlalchemy.orm import Session, joinedload

from backend.config import settings
from backend.database import get_db
from backend.events import broadcaster
from backend.models import (
    CartItem,
    Coupon,
    Customer,
    CustomerAddress,
    DeliveryInfo,
    Inventory,
    Notification,
    Order,
    OrderItem,
    Payment,
    PlatformSetting,
    Product,
    Seller,
    SellerServiceArea,
    ShoppingCart,
)
from backend.schemas import (
    AddressCreate,
    CancelOrderRequest,
    CartItemAdd,
    CartItemUpdate,
    CartSyncRequest,
    CheckoutCreateOrderRequest,
    CouponValidateRequest,
    CustomerProfileUpdate,
    VerifyPaymentRequest,
)
from backend.security import (
    get_current_customer,
    normalize_indian_phone,
    validate_pincode,
    verify_razorpay_signature,
)

router = APIRouter(prefix="/api/customer", tags=["Customer"])

VALID_PAYMENT_METHODS = {"UPI", "Debit Card", "Credit Card", "Net Banking", "Cash on Delivery"}
CANCELLABLE_STATUSES = {"Order Placed", "Seller Confirmed"}


def _get_platform_delivery_settings(db: Session) -> tuple[float, float]:
    fee_row = db.query(PlatformSetting).filter(PlatformSetting.key == "delivery_fee").first()
    thresh_row = db.query(PlatformSetting).filter(PlatformSetting.key == "free_delivery_threshold").first()
    delivery_fee = float(fee_row.value) if fee_row else 29.0
    free_threshold = float(thresh_row.value) if thresh_row else 299.0
    return delivery_fee, free_threshold


def _ensure_cart(db: Session, customer_id: int) -> ShoppingCart:
    cart = (
        db.query(ShoppingCart)
        .options(
            joinedload(ShoppingCart.items).joinedload(CartItem.product).joinedload(Product.images),
            joinedload(ShoppingCart.items).joinedload(CartItem.product).joinedload(Product.inventory),
            joinedload(ShoppingCart.items).joinedload(CartItem.product).joinedload(Product.seller),
        )
        .filter(ShoppingCart.customer_id == customer_id)
        .first()
    )
    if not cart:
        cart = ShoppingCart(customer_id=customer_id)
        db.add(cart)
        db.commit()
        db.refresh(cart)
    return cart


def _serialize_cart(db: Session, cart: ShoppingCart) -> dict:
    fee_cfg, free_thresh = _get_platform_delivery_settings(db)
    items_out = []
    subtotal = 0.0
    mrp_total = 0.0

    for item in cart.items:
        p = item.product
        if not p:
            continue
        inv = p.inventory
        stock = inv.stock_quantity if inv else 0
        available = bool(inv and inv.is_available and stock > 0 and p.is_active and p.admin_approved)
        imgs = sorted(p.images, key=lambda i: (not i.is_primary, i.sort_order))
        line_total = round(p.selling_price * item.quantity, 2)
        line_mrp = round(p.original_price * item.quantity, 2)
        if available:
            subtotal += line_total
            mrp_total += line_mrp

        items_out.append({
            "product_id": p.id,
            "name": p.name,
            "unit_label": p.unit_label,
            "selling_price": p.selling_price,
            "original_price": p.original_price,
            "discount_percent": p.discount_percent,
            "quantity": item.quantity,
            "line_total": line_total,
            "stock_quantity": stock,
            "is_available": available,
            "seller_id": p.seller_id,
            "seller_name": p.seller.business_name if p.seller else "",
            "image_url": imgs[0].image_url if imgs else None,
        })

    subtotal = round(subtotal, 2)
    mrp_total = round(mrp_total, 2)
    savings = round(max(0.0, mrp_total - subtotal), 2)
    delivery_fee = 0.0 if (subtotal == 0 or subtotal >= free_thresh) else fee_cfg
    total_amount = round(subtotal + delivery_fee, 2)

    return {
        "items": items_out,
        "item_count": sum(i["quantity"] for i in items_out),
        "subtotal": subtotal,
        "mrp_total": mrp_total,
        "product_savings": savings,
        "delivery_fee": delivery_fee,
        "free_delivery_threshold": free_thresh,
        "total_amount": total_amount,
    }


def _compute_coupon_discount(db: Session, code: Optional[str], subtotal: float) -> tuple[float, Optional[str]]:
    if not code:
        return 0.0, None
    cleaned = code.strip().upper()
    coupon = db.query(Coupon).filter(Coupon.code == cleaned, Coupon.is_active.is_(True)).first()
    if not coupon:
        raise HTTPException(status_code=400, detail=f"Coupon '{cleaned}' is invalid or inactive.")
    if coupon.expires_at:
        exp = coupon.expires_at if coupon.expires_at.tzinfo else coupon.expires_at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) > exp:
            raise HTTPException(status_code=400, detail=f"Coupon '{cleaned}' has expired.")
    if subtotal < coupon.min_order_amount:
        raise HTTPException(
            status_code=400,
            detail=f"Minimum order of ₹{coupon.min_order_amount:.0f} required for coupon '{cleaned}'.",
        )
    if coupon.discount_type == "percent":
        discount = subtotal * (coupon.discount_value / 100.0)
        if coupon.max_discount:
            discount = min(discount, coupon.max_discount)
    else:
        discount = coupon.discount_value
    return round(min(discount, subtotal), 2), coupon.code


# --- Profile ---
@router.get("/profile")
def get_profile(customer: Customer = Depends(get_current_customer)):
    return {
        "id": customer.id,
        "phone": customer.phone,
        "name": customer.name,
        "email": customer.email,
        "created_at": customer.created_at,
    }


@router.put("/profile")
def update_profile(
    payload: CustomerProfileUpdate,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    if payload.name is not None:
        customer.name = payload.name.strip()
    if payload.email is not None:
        customer.email = payload.email.strip().lower() or None
    db.commit()
    db.refresh(customer)
    return {
        "id": customer.id,
        "phone": customer.phone,
        "name": customer.name,
        "email": customer.email,
    }


# --- Addresses ---
@router.get("/addresses")
def list_addresses(customer: Customer = Depends(get_current_customer), db: Session = Depends(get_db)):
    addrs = (
        db.query(CustomerAddress)
        .filter(CustomerAddress.customer_id == customer.id)
        .order_by(CustomerAddress.is_default.desc(), CustomerAddress.id.desc())
        .all()
    )
    return {"addresses": addrs}


@router.post("/addresses", status_code=status.HTTP_201_CREATED)
def create_address(
    payload: AddressCreate,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    phone = normalize_indian_phone(payload.phone)
    pincode = validate_pincode(payload.pincode)

    existing_count = db.query(CustomerAddress).filter(CustomerAddress.customer_id == customer.id).count()
    make_default = payload.is_default or existing_count == 0
    if make_default:
        db.query(CustomerAddress).filter(CustomerAddress.customer_id == customer.id).update({"is_default": False})

    addr = CustomerAddress(
        customer_id=customer.id,
        label=payload.label.strip(),
        full_name=payload.full_name.strip(),
        phone=phone,
        address_line1=payload.address_line1.strip(),
        address_line2=payload.address_line2.strip() if payload.address_line2 else None,
        landmark=payload.landmark.strip() if payload.landmark else None,
        locality=payload.locality.strip(),
        city=payload.city.strip(),
        state=payload.state.strip(),
        pincode=pincode,
        is_default=make_default,
    )
    db.add(addr)
    db.commit()
    db.refresh(addr)
    return {"address": addr}


@router.post("/addresses/{address_id}/default")
def set_default_address(
    address_id: int,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    addr = (
        db.query(CustomerAddress)
        .filter(CustomerAddress.id == address_id, CustomerAddress.customer_id == customer.id)
        .first()
    )
    if not addr:
        raise HTTPException(status_code=404, detail="Address not found.")
    db.query(CustomerAddress).filter(CustomerAddress.customer_id == customer.id).update({"is_default": False})
    addr.is_default = True
    db.commit()
    return {"message": "Default delivery address updated."}


@router.delete("/addresses/{address_id}")
def delete_address(
    address_id: int,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    addr = (
        db.query(CustomerAddress)
        .filter(CustomerAddress.id == address_id, CustomerAddress.customer_id == customer.id)
        .first()
    )
    if not addr:
        raise HTTPException(status_code=404, detail="Address not found.")
    was_default = addr.is_default
    db.delete(addr)
    db.flush()
    if was_default:
        next_addr = db.query(CustomerAddress).filter(CustomerAddress.customer_id == customer.id).first()
        if next_addr:
            next_addr.is_default = True
    db.commit()
    return {"message": "Address deleted."}


# --- Shopping Cart ---
@router.get("/cart")
def get_cart(customer: Customer = Depends(get_current_customer), db: Session = Depends(get_db)):
    cart = _ensure_cart(db, customer.id)
    return _serialize_cart(db, cart)


@router.post("/cart/items")
def add_to_cart(
    payload: CartItemAdd,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    product = (
        db.query(Product)
        .options(joinedload(Product.inventory), joinedload(Product.seller))
        .filter(Product.id == payload.product_id, Product.is_active.is_(True), Product.admin_approved.is_(True))
        .first()
    )
    if not product or not product.seller or product.seller.approval_status != "approved":
        raise HTTPException(status_code=404, detail="Product not found or unavailable.")

    inv = product.inventory
    if not inv or not inv.is_available or inv.stock_quantity < payload.quantity:
        avail = inv.stock_quantity if (inv and inv.is_available) else 0
        raise HTTPException(status_code=400, detail=f"Only {avail} unit(s) available in stock.")

    cart = _ensure_cart(db, customer.id)
    item = db.query(CartItem).filter(CartItem.cart_id == cart.id, CartItem.product_id == product.id).first()
    new_qty = (item.quantity + payload.quantity) if item else payload.quantity
    if new_qty > inv.stock_quantity:
        raise HTTPException(status_code=400, detail=f"Cannot exceed available stock ({inv.stock_quantity}).")

    if item:
        item.quantity = new_qty
    else:
        db.add(CartItem(cart_id=cart.id, product_id=product.id, quantity=payload.quantity))
    db.commit()

    cart = _ensure_cart(db, customer.id)
    return _serialize_cart(db, cart)


@router.patch("/cart/items/{product_id}")
def update_cart_item(
    product_id: int,
    payload: CartItemUpdate,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    cart = _ensure_cart(db, customer.id)
    item = db.query(CartItem).filter(CartItem.cart_id == cart.id, CartItem.product_id == product_id).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not in cart.")

    if payload.quantity == 0:
        db.delete(item)
    else:
        inv = db.query(Inventory).filter(Inventory.product_id == product_id).first()
        if not inv or not inv.is_available or payload.quantity > inv.stock_quantity:
            avail = inv.stock_quantity if (inv and inv.is_available) else 0
            raise HTTPException(status_code=400, detail=f"Only {avail} unit(s) available.")
        item.quantity = payload.quantity
    db.commit()

    cart = _ensure_cart(db, customer.id)
    return _serialize_cart(db, cart)


@router.delete("/cart/items/{product_id}")
def remove_cart_item(
    product_id: int,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    cart = _ensure_cart(db, customer.id)
    item = db.query(CartItem).filter(CartItem.cart_id == cart.id, CartItem.product_id == product_id).first()
    if item:
        db.delete(item)
        db.commit()
    cart = _ensure_cart(db, customer.id)
    return _serialize_cart(db, cart)


@router.delete("/cart")
def clear_cart(customer: Customer = Depends(get_current_customer), db: Session = Depends(get_db)):
    cart = _ensure_cart(db, customer.id)
    db.query(CartItem).filter(CartItem.cart_id == cart.id).delete()
    db.commit()
    cart = _ensure_cart(db, customer.id)
    return _serialize_cart(db, cart)


@router.post("/cart/sync")
def sync_guest_cart(
    payload: CartSyncRequest,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    cart = _ensure_cart(db, customer.id)
    for g_item in payload.items:
        product = (
            db.query(Product)
            .options(joinedload(Product.inventory))
            .filter(Product.id == g_item.product_id, Product.is_active.is_(True), Product.admin_approved.is_(True))
            .first()
        )
        if not product or not product.inventory or not product.inventory.is_available:
            continue
        max_qty = product.inventory.stock_quantity
        if max_qty <= 0:
            continue
        existing = db.query(CartItem).filter(CartItem.cart_id == cart.id, CartItem.product_id == product.id).first()
        if existing:
            existing.quantity = min(max_qty, max(existing.quantity, g_item.quantity))
        else:
            db.add(CartItem(cart_id=cart.id, product_id=product.id, quantity=min(max_qty, g_item.quantity)))
    db.commit()
    cart = _ensure_cart(db, customer.id)
    return _serialize_cart(db, cart)


# --- Coupons ---
@router.post("/coupons/validate")
def validate_coupon(
    payload: CouponValidateRequest,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    discount, code = _compute_coupon_discount(db, payload.code, payload.subtotal)
    return {"valid": True, "code": code, "discount_amount": discount}


# --- Checkout & Payments ---
@router.post("/checkout/create-order", status_code=status.HTTP_201_CREATED)
def create_checkout_order(
    payload: CheckoutCreateOrderRequest,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    if payload.payment_method not in VALID_PAYMENT_METHODS:
        raise HTTPException(status_code=400, detail="Unsupported payment method.")

    address = (
        db.query(CustomerAddress)
        .filter(CustomerAddress.id == payload.address_id, CustomerAddress.customer_id == customer.id)
        .first()
    )
    if not address:
        raise HTTPException(status_code=404, detail="Selected delivery address not found.")

    cart = _ensure_cart(db, customer.id)
    if not cart.items:
        raise HTTPException(status_code=400, detail="Your shopping cart is empty.")

    # Validate availability, serviceability, and atomically deduct stock
    subtotal = 0.0
    order_items_to_create: List[OrderItem] = []
    notified_sellers: set[int] = set()

    for item in cart.items:
        product = (
            db.query(Product)
            .options(joinedload(Product.images), joinedload(Product.seller))
            .filter(Product.id == item.product_id)
            .first()
        )
        if (
            not product
            or not product.is_active
            or not product.admin_approved
            or not product.seller
            or product.seller.approval_status != "approved"
            or not product.seller.is_active
        ):
            db.rollback()
            raise HTTPException(status_code=400, detail=f"Product '{product.name if product else item.product_id}' is no longer available.")

        # Check delivery serviceability for seller -> customer PIN code
        serviceable = (
            db.query(SellerServiceArea)
            .filter(
                SellerServiceArea.seller_id == product.seller_id,
                SellerServiceArea.pincode == address.pincode,
                SellerServiceArea.is_active.is_(True),
            )
            .first()
        )
        if not serviceable:
            db.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"'{product.name}' cannot be delivered to PIN {address.pincode}.",
            )

        # Atomic conditional stock deduction to prevent overselling
        res = db.execute(
            update(Inventory)
            .where(
                Inventory.product_id == product.id,
                Inventory.is_available.is_(True),
                Inventory.stock_quantity >= item.quantity,
            )
            .values(stock_quantity=Inventory.stock_quantity - item.quantity)
        )
        if res.rowcount == 0:
            db.rollback()
            raise HTTPException(
                status_code=400,
                detail=f"Insufficient inventory for '{product.name}'. Please update your cart.",
            )

        line_sub = round(product.selling_price * item.quantity, 2)
        subtotal += line_sub
        imgs = sorted(product.images, key=lambda i: (not i.is_primary, i.sort_order))
        order_items_to_create.append(
            OrderItem(
                product_id=product.id,
                seller_id=product.seller_id,
                product_name=product.name,
                unit_label=product.unit_label,
                image_url=imgs[0].image_url if imgs else None,
                quantity=item.quantity,
                unit_price=product.selling_price,
                original_price=product.original_price,
                subtotal=line_sub,
                item_status="Order Placed",
            )
        )
        notified_sellers.add(product.seller_id)

    subtotal = round(subtotal, 2)
    discount_amount, applied_coupon = _compute_coupon_discount(db, payload.coupon_code, subtotal)
    fee_cfg, free_thresh = _get_platform_delivery_settings(db)
    delivery_fee = 0.0 if subtotal >= free_thresh else fee_cfg
    total_amount = round(max(1.0, subtotal - discount_amount + delivery_fee), 2)

    order_num = f"ZB-{datetime.now(timezone.utc).strftime('%y%m%d')}-{secrets.token_hex(3).upper()}"
    is_cod = payload.payment_method == "Cash on Delivery"

    order = Order(
        order_number=order_num,
        customer_id=customer.id,
        status="Order Placed" if is_cod else "Order Placed",
        subtotal=subtotal,
        discount_amount=discount_amount,
        coupon_code=applied_coupon,
        delivery_fee=delivery_fee,
        total_amount=total_amount,
    )
    db.add(order)
    db.flush()

    for oi in order_items_to_create:
        oi.order_id = order.id
        db.add(oi)

    db.add(
        DeliveryInfo(
            order_id=order.id,
            full_name=address.full_name,
            phone=address.phone,
            address_line1=address.address_line1,
            address_line2=address.address_line2,
            landmark=address.landmark,
            locality=address.locality,
            city=address.city,
            state=address.state,
            pincode=address.pincode,
            delivery_fee=delivery_fee,
            serviceable=True,
            delivery_note=payload.delivery_note,
        )
    )

    razorpay_order_id = None
    gateway = "cod"
    if not is_cod:
        amount_paise = int(round(total_amount * 100))
        if settings.razorpay_configured:
            gateway = "razorpay"
            try:
                rp_resp = httpx.post(
                    "https://api.razorpay.com/v1/orders",
                    auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
                    json={
                        "amount": amount_paise,
                        "currency": "INR",
                        "receipt": order.order_number,
                    },
                    timeout=10.0,
                )
                rp_resp.raise_for_status()
                razorpay_order_id = rp_resp.json()["id"]
            except Exception as exc:
                db.rollback()
                raise HTTPException(status_code=502, detail=f"Payment gateway error: {exc}")
        else:
            if settings.is_production:
                db.rollback()
                raise HTTPException(status_code=503, detail="Razorpay is not configured in production.")
            gateway = "dev_razorpay_test"
            razorpay_order_id = f"order_dev_{secrets.token_hex(6)}"

    payment = Payment(
        order_id=order.id,
        method=payload.payment_method,
        gateway=gateway,
        razorpay_order_id=razorpay_order_id,
        amount=total_amount,
        currency="INR",
        status="Pending",
    )
    db.add(payment)

    # Clear cart only after order creation succeeds (for COD immediately; for online, cleared too and order is pending payment)
    db.query(CartItem).filter(CartItem.cart_id == cart.id).delete()

    # Notify sellers on COD immediately (for online, notify after payment verification)
    if is_cod:
        for sid in notified_sellers:
            db.add(
                Notification(
                    recipient_role="seller",
                    recipient_id=sid,
                    title="New COD Order Received",
                    message=f"Order {order.order_number} (₹{order.total_amount:.2f}) placed for PIN {address.pincode}.",
                    event_type="order_created",
                )
            )

    db.commit()
    db.refresh(order)

    if is_cod:
        broadcaster.publish("order_created", {"order_id": order.id, "order_number": order.order_number, "seller_ids": list(notified_sellers)})
        broadcaster.publish("inventory_updated", {"order_id": order.id})

    response = {
        "order_id": order.id,
        "order_number": order.order_number,
        "status": order.status,
        "total_amount": order.total_amount,
        "payment_method": payload.payment_method,
        "payment_status": payment.status,
        "gateway": gateway,
        "requires_online_payment": not is_cod,
    }
    if not is_cod:
        response["razorpay_order_id"] = razorpay_order_id
        response["razorpay_key_id"] = settings.RAZORPAY_KEY_ID if settings.razorpay_configured else "rzp_test_dev_mode"
        response["amount_paise"] = int(round(total_amount * 100))
        if gateway == "dev_razorpay_test":
            # In dev testing mode only, provide helper signature instructions (still verified server-side!)
            test_pay_id = f"pay_dev_{secrets.token_hex(6)}"
            test_sig = hmac.new(
                settings.JWT_SECRET_KEY.encode("utf-8"),
                f"{razorpay_order_id}|{test_pay_id}".encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
            response["dev_test_payment"] = {
                "razorpay_order_id": razorpay_order_id,
                "razorpay_payment_id": test_pay_id,
                "razorpay_signature": test_sig,
            }

    return response


@router.post("/checkout/verify-payment")
def verify_checkout_payment(
    payload: VerifyPaymentRequest,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    order = (
        db.query(Order)
        .options(joinedload(Order.payment), joinedload(Order.items), joinedload(Order.delivery_info))
        .filter(Order.id == payload.order_id, Order.customer_id == customer.id)
        .first()
    )
    if not order or not order.payment:
        raise HTTPException(status_code=404, detail="Order or payment record not found.")

    payment = order.payment
    if payment.status == "Paid":
        return {"verified": True, "order_id": order.id, "order_number": order.order_number, "payment_status": "Paid"}

    if payment.razorpay_order_id != payload.razorpay_order_id:
        payment.status = "Failed"
        db.commit()
        raise HTTPException(status_code=400, detail="Mismatched Razorpay order ID.")

    secret = settings.RAZORPAY_KEY_SECRET if settings.razorpay_configured else settings.JWT_SECRET_KEY
    if not verify_razorpay_signature(
        payload.razorpay_order_id, payload.razorpay_payment_id, payload.razorpay_signature, secret
    ):
        payment.status = "Failed"
        db.commit()
        raise HTTPException(status_code=400, detail="Payment signature verification failed. Order not marked as paid.")

    payment.razorpay_payment_id = payload.razorpay_payment_id
    payment.razorpay_signature = payload.razorpay_signature
    payment.status = "Paid"
    payment.verified_at = datetime.now(timezone.utc)

    seller_ids = {item.seller_id for item in order.items}
    pin = order.delivery_info.pincode if order.delivery_info else ""
    for sid in seller_ids:
        db.add(
            Notification(
                recipient_role="seller",
                recipient_id=sid,
                title="New Paid Order Received",
                message=f"Order {order.order_number} (₹{order.total_amount:.2f}) paid via {payment.method} for PIN {pin}.",
                event_type="order_created",
            )
        )

    db.commit()
    broadcaster.publish("order_created", {"order_id": order.id, "order_number": order.order_number, "seller_ids": list(seller_ids)})
    broadcaster.publish("inventory_updated", {"order_id": order.id})

    return {
        "verified": True,
        "order_id": order.id,
        "order_number": order.order_number,
        "payment_status": payment.status,
    }


# --- Orders ---
def _serialize_order(o: Order) -> dict:
    return {
        "id": o.id,
        "order_number": o.order_number,
        "status": o.status,
        "subtotal": o.subtotal,
        "discount_amount": o.discount_amount,
        "coupon_code": o.coupon_code,
        "delivery_fee": o.delivery_fee,
        "total_amount": o.total_amount,
        "cancellation_reason": o.cancellation_reason,
        "created_at": o.created_at,
        "updated_at": o.updated_at,
        "items": [
            {
                "id": it.id,
                "product_id": it.product_id,
                "seller_id": it.seller_id,
                "product_name": it.product_name,
                "unit_label": it.unit_label,
                "image_url": it.image_url,
                "quantity": it.quantity,
                "unit_price": it.unit_price,
                "original_price": it.original_price,
                "subtotal": it.subtotal,
                "item_status": it.item_status,
            }
            for it in o.items
        ],
        "payment": {
            "method": o.payment.method,
            "gateway": o.payment.gateway,
            "status": o.payment.status,
            "razorpay_payment_id": o.payment.razorpay_payment_id,
        }
        if o.payment
        else None,
        "delivery_info": {
            "full_name": o.delivery_info.full_name,
            "phone": o.delivery_info.phone,
            "address_line1": o.delivery_info.address_line1,
            "address_line2": o.delivery_info.address_line2,
            "landmark": o.delivery_info.landmark,
            "locality": o.delivery_info.locality,
            "city": o.delivery_info.city,
            "state": o.delivery_info.state,
            "pincode": o.delivery_info.pincode,
            "delivery_note": o.delivery_info.delivery_note,
        }
        if o.delivery_info
        else None,
    }


@router.get("/orders")
def list_customer_orders(customer: Customer = Depends(get_current_customer), db: Session = Depends(get_db)):
    orders = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.payment), joinedload(Order.delivery_info))
        .filter(Order.customer_id == customer.id)
        .order_by(Order.id.desc())
        .all()
    )
    return {"orders": [_serialize_order(o) for o in orders]}


@router.get("/orders/{order_id}")
def get_customer_order(
    order_id: int,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    order = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.payment), joinedload(Order.delivery_info))
        .filter(Order.id == order_id, Order.customer_id == customer.id)
        .first()
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    return {"order": _serialize_order(order)}


@router.post("/orders/{order_id}/cancel")
def cancel_customer_order(
    order_id: int,
    payload: CancelOrderRequest,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    order = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.payment))
        .filter(Order.id == order_id, Order.customer_id == customer.id)
        .first()
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    if order.status not in CANCELLABLE_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"Order in status '{order.status}' cannot be cancelled.",
        )

    order.status = "Cancelled"
    order.cancellation_reason = payload.reason
    for item in order.items:
        item.item_status = "Cancelled"
        db.execute(
            update(Inventory)
            .where(Inventory.product_id == item.product_id)
            .values(stock_quantity=Inventory.stock_quantity + item.quantity)
        )
    if order.payment and order.payment.status == "Paid":
        order.payment.status = "Refunded"

    db.commit()
    broadcaster.publish("order_updated", {"order_id": order.id, "status": "Cancelled"})
    broadcaster.publish("inventory_updated", {"order_id": order.id})
    return {"message": "Order cancelled and inventory restored.", "status": order.status}


# --- Notifications ---
@router.get("/notifications")
def get_customer_notifications(customer: Customer = Depends(get_current_customer), db: Session = Depends(get_db)):
    notes = (
        db.query(Notification)
        .filter(Notification.recipient_role == "customer", Notification.recipient_id == customer.id)
        .order_by(Notification.id.desc())
        .limit(30)
        .all()
    )
    return {"notifications": notes}


@router.post("/notifications/read")
def mark_customer_notifications_read(customer: Customer = Depends(get_current_customer), db: Session = Depends(get_db)):
    db.query(Notification).filter(
        Notification.recipient_role == "customer",
        Notification.recipient_id == customer.id,
        Notification.is_read.is_(False),
    ).update({"is_read": True})
    db.commit()
    return {"message": "Notifications marked as read."}
