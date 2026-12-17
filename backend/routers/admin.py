import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from backend.database import get_db
from backend.events import broadcaster
from backend.models import (
    Administrator,
    Banner,
    Category,
    Coupon,
    Customer,
    Notification,
    Order,
    PlatformSetting,
    Product,
    Seller,
)
from backend.schemas import (
    BannerCreateRequest,
    CategoryCreateRequest,
    CouponCreateRequest,
    PlatformSettingUpdate,
    ProductAdminStatusRequest,
    SellerApprovalRequest,
)
from backend.security import get_current_admin

router = APIRouter(prefix="/api/admin", tags=["Admin"])


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or f"cat-{secrets.token_hex(2)}"


@router.get("/dashboard")
def get_admin_dashboard(admin: Administrator = Depends(get_current_admin), db: Session = Depends(get_db)):
    total_customers = db.query(Customer).count()
    total_sellers = db.query(Seller).count()
    pending_sellers = db.query(Seller).filter(Seller.approval_status == "pending").count()
    approved_sellers = db.query(Seller).filter(Seller.approval_status == "approved").count()
    total_products = db.query(Product).count()
    orders = db.query(Order).all()

    gmv = sum(o.total_amount for o in orders if o.status != "Cancelled")
    delivered_rev = sum(o.total_amount for o in orders if o.status == "Delivered")
    status_breakdown = {}
    for o in orders:
        status_breakdown[o.status] = status_breakdown.get(o.status, 0) + 1

    return {
        "admin": {"id": admin.id, "name": admin.name, "email": admin.email},
        "stats": {
            "total_customers": total_customers,
            "total_sellers": total_sellers,
            "pending_sellers": pending_sellers,
            "approved_sellers": approved_sellers,
            "total_products": total_products,
            "total_orders": len(orders),
            "gross_merchandise_value": round(gmv, 2),
            "delivered_revenue": round(delivered_rev, 2),
        },
        "order_status_breakdown": status_breakdown,
    }


# --- Customers ---
@router.get("/customers")
def list_customers(admin: Administrator = Depends(get_current_admin), db: Session = Depends(get_db)):
    customers = db.query(Customer).order_by(Customer.id.desc()).all()
    return {
        "customers": [
            {
                "id": c.id,
                "phone": c.phone,
                "name": c.name,
                "email": c.email,
                "is_active": c.is_active,
                "created_at": c.created_at,
                "order_count": len(c.orders),
            }
            for c in customers
        ]
    }


@router.patch("/customers/{customer_id}/toggle-active")
def toggle_customer_active(
    customer_id: int,
    admin: Administrator = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    c = db.query(Customer).filter(Customer.id == customer_id).first()
    if not c:
        raise HTTPException(status_code=404, detail="Customer not found.")
    c.is_active = not c.is_active
    db.commit()
    return {"id": c.id, "is_active": c.is_active}


# --- Sellers ---
@router.get("/sellers")
def list_sellers(admin: Administrator = Depends(get_current_admin), db: Session = Depends(get_db)):
    sellers = db.query(Seller).options(joinedload(Seller.service_areas)).order_by(Seller.id.desc()).all()
    return {
        "sellers": [
            {
                "id": s.id,
                "business_name": s.business_name,
                "owner_name": s.owner_name,
                "email": s.email,
                "phone": s.phone,
                "gst_number": s.gst_number,
                "fssai_license": s.fssai_license,
                "city": s.city,
                "state": s.state,
                "pincode": s.pincode,
                "approval_status": s.approval_status,
                "rejection_reason": s.rejection_reason,
                "is_active": s.is_active,
                "product_count": len(s.products),
                "service_pincodes": [a.pincode for a in s.service_areas],
                "created_at": s.created_at,
            }
            for s in sellers
        ]
    }


@router.patch("/sellers/{seller_id}/approval")
def update_seller_approval(
    seller_id: int,
    payload: SellerApprovalRequest,
    admin: Administrator = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    if payload.approval_status not in {"approved", "rejected", "suspended", "pending"}:
        raise HTTPException(status_code=400, detail="Invalid approval_status.")

    seller = db.query(Seller).filter(Seller.id == seller_id).first()
    if not seller:
        raise HTTPException(status_code=404, detail="Seller not found.")

    seller.approval_status = payload.approval_status
    seller.rejection_reason = payload.rejection_reason
    db.add(
        Notification(
            recipient_role="seller",
            recipient_id=seller.id,
            title=f"Seller Account {payload.approval_status.title()}",
            message=f"Your seller account '{seller.business_name}' status was updated to '{payload.approval_status}'.",
            event_type="seller_approval",
        )
    )
    db.commit()
    broadcaster.publish("seller_updated", {"seller_id": seller.id, "approval_status": seller.approval_status})
    return {"id": seller.id, "approval_status": seller.approval_status}


# --- Categories ---
@router.get("/categories")
def admin_list_categories(admin: Administrator = Depends(get_current_admin), db: Session = Depends(get_db)):
    cats = db.query(Category).order_by(Category.display_order.asc()).all()
    return {"categories": cats}


@router.post("/categories", status_code=status.HTTP_201_CREATED)
def admin_create_category(
    payload: CategoryCreateRequest,
    admin: Administrator = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    slug = _slugify(payload.name)
    if db.query(Category).filter(Category.slug == slug).first():
        raise HTTPException(status_code=409, detail="Category with similar name already exists.")
    cat = Category(
        name=payload.name.strip(),
        slug=slug,
        description=payload.description,
        icon_emoji=payload.icon_emoji,
        display_order=payload.display_order,
        is_active=payload.is_active,
    )
    db.add(cat)
    db.commit()
    db.refresh(cat)
    broadcaster.publish("category_updated", {"category_id": cat.id})
    return {"category": cat}


@router.put("/categories/{category_id}")
def admin_update_category(
    category_id: int,
    payload: CategoryCreateRequest,
    admin: Administrator = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    cat = db.query(Category).filter(Category.id == category_id).first()
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found.")
    cat.name = payload.name.strip()
    cat.description = payload.description
    cat.icon_emoji = payload.icon_emoji
    cat.display_order = payload.display_order
    cat.is_active = payload.is_active
    db.commit()
    broadcaster.publish("category_updated", {"category_id": cat.id})
    return {"category": cat}


# --- Products Review ---
@router.get("/products")
def admin_list_products(admin: Administrator = Depends(get_current_admin), db: Session = Depends(get_db)):
    products = (
        db.query(Product)
        .options(
            joinedload(Product.seller),
            joinedload(Product.category),
            joinedload(Product.inventory),
            joinedload(Product.images),
        )
        .order_by(Product.id.desc())
        .all()
    )
    return {
        "products": [
            {
                "id": p.id,
                "name": p.name,
                "unit_label": p.unit_label,
                "selling_price": p.selling_price,
                "original_price": p.original_price,
                "category_name": p.category.name if p.category else "",
                "seller_name": p.seller.business_name if p.seller else "",
                "stock_quantity": p.inventory.stock_quantity if p.inventory else 0,
                "is_active": p.is_active,
                "admin_approved": p.admin_approved,
                "primary_image": p.images[0].image_url if p.images else None,
            }
            for p in products
        ]
    }


@router.patch("/products/{product_id}/status")
def admin_update_product_status(
    product_id: int,
    payload: ProductAdminStatusRequest,
    admin: Administrator = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    prod = db.query(Product).filter(Product.id == product_id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found.")
    if payload.admin_approved is not None:
        prod.admin_approved = payload.admin_approved
    if payload.is_active is not None:
        prod.is_active = payload.is_active
    db.commit()
    broadcaster.publish("product_updated", {"action": "admin_status", "product_id": prod.id})
    return {"id": prod.id, "admin_approved": prod.admin_approved, "is_active": prod.is_active}


# --- Orders ---
@router.get("/orders")
def admin_list_orders(admin: Administrator = Depends(get_current_admin), db: Session = Depends(get_db)):
    orders = (
        db.query(Order)
        .options(
            joinedload(Order.customer),
            joinedload(Order.items),
            joinedload(Order.payment),
            joinedload(Order.delivery_info),
        )
        .order_by(Order.id.desc())
        .all()
    )
    return {
        "orders": [
            {
                "id": o.id,
                "order_number": o.order_number,
                "status": o.status,
                "total_amount": o.total_amount,
                "customer_phone": o.customer.phone if o.customer else "",
                "customer_name": (o.delivery_info.full_name if o.delivery_info else None) or (o.customer.name if o.customer else ""),
                "pincode": o.delivery_info.pincode if o.delivery_info else "",
                "city": o.delivery_info.city if o.delivery_info else "",
                "payment_method": o.payment.method if o.payment else "",
                "payment_status": o.payment.status if o.payment else "",
                "item_count": sum(i.quantity for i in o.items),
                "created_at": o.created_at,
            }
            for o in orders
        ]
    }


# --- Banners ---
@router.get("/banners")
def admin_list_banners(admin: Administrator = Depends(get_current_admin), db: Session = Depends(get_db)):
    return {"banners": db.query(Banner).order_by(Banner.display_order.asc()).all()}


@router.post("/banners", status_code=status.HTTP_201_CREATED)
def admin_create_banner(
    payload: BannerCreateRequest,
    admin: Administrator = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    banner = Banner(
        title=payload.title.strip(),
        subtitle=payload.subtitle.strip(),
        badge_text=payload.badge_text,
        cta_text=payload.cta_text,
        target_category_slug=payload.target_category_slug,
        bg_gradient=payload.bg_gradient,
        display_order=payload.display_order,
        is_active=payload.is_active,
    )
    db.add(banner)
    db.commit()
    db.refresh(banner)
    broadcaster.publish("banner_updated", {"banner_id": banner.id})
    return {"banner": banner}


@router.delete("/banners/{banner_id}")
def admin_delete_banner(banner_id: int, admin: Administrator = Depends(get_current_admin), db: Session = Depends(get_db)):
    banner = db.query(Banner).filter(Banner.id == banner_id).first()
    if not banner:
        raise HTTPException(status_code=404, detail="Banner not found.")
    db.delete(banner)
    db.commit()
    broadcaster.publish("banner_updated", {"banner_id": banner_id})
    return {"message": "Banner deleted."}


# --- Coupons ---
@router.get("/coupons")
def admin_list_coupons(admin: Administrator = Depends(get_current_admin), db: Session = Depends(get_db)):
    return {"coupons": db.query(Coupon).order_by(Coupon.id.desc()).all()}


@router.post("/coupons", status_code=status.HTTP_201_CREATED)
def admin_create_coupon(
    payload: CouponCreateRequest,
    admin: Administrator = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    code = payload.code.strip().upper()
    if db.query(Coupon).filter(Coupon.code == code).first():
        raise HTTPException(status_code=409, detail="Coupon code already exists.")
    coupon = Coupon(
        code=code,
        description=payload.description.strip(),
        discount_type=payload.discount_type,
        discount_value=payload.discount_value,
        min_order_amount=payload.min_order_amount,
        max_discount=payload.max_discount,
        is_active=payload.is_active,
    )
    db.add(coupon)
    db.commit()
    db.refresh(coupon)
    return {"coupon": coupon}


@router.delete("/coupons/{coupon_id}")
def admin_delete_coupon(coupon_id: int, admin: Administrator = Depends(get_current_admin), db: Session = Depends(get_db)):
    coupon = db.query(Coupon).filter(Coupon.id == coupon_id).first()
    if not coupon:
        raise HTTPException(status_code=404, detail="Coupon not found.")
    db.delete(coupon)
    db.commit()
    return {"message": "Coupon deleted."}


# --- Platform Settings ---
@router.get("/settings")
def admin_get_settings(admin: Administrator = Depends(get_current_admin), db: Session = Depends(get_db)):
    rows = db.query(PlatformSetting).all()
    return {"settings": {r.key: r.value for r in rows}, "details": rows}


@router.put("/settings")
def admin_update_settings(
    payload: PlatformSettingUpdate,
    admin: Administrator = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    for key, val in payload.settings.items():
        row = db.query(PlatformSetting).filter(PlatformSetting.key == key).first()
        if row:
            row.value = str(val)
        else:
            db.add(PlatformSetting(key=key, value=str(val)))
    db.commit()
    broadcaster.publish("settings_updated", payload.settings)
    return {"message": "Platform settings updated."}
