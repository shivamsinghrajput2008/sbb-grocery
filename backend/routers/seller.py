import json
import re
import secrets
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import update
from sqlalchemy.orm import Session, joinedload

from backend.config import settings
from backend.database import get_db
from backend.events import broadcaster
from backend.models import (
    Category,
    Inventory,
    Notification,
    Order,
    OrderItem,
    Product,
    ProductImage,
    Seller,
    SellerServiceArea,
)
from backend.schemas import (
    InventoryUpdateRequest,
    ProductCreateRequest,
    ProductUpdateRequest,
    SellerOrderStatusUpdate,
    ServiceAreaCreateRequest,
)
from backend.security import get_approved_seller, get_current_seller, validate_pincode

router = APIRouter(prefix="/api/seller", tags=["Seller"])

ALLOWED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".svg"}
SELLER_ORDER_STATUSES = [
    "Order Placed",
    "Seller Confirmed",
    "Preparing Order",
    "Packed",
    "Out for Delivery",
    "Delivered",
    "Cancelled",
]


def _slugify(text: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "product"
    return f"{base}-{secrets.token_hex(3)}"


def _serialize_seller_product(p: Product) -> dict:
    inv = p.inventory
    imgs = [img.image_url for img in sorted(p.images, key=lambda i: (not i.is_primary, i.sort_order))]
    specs = {}
    if p.specifications:
        try:
            specs = json.loads(p.specifications)
        except Exception:
            specs = {}
    return {
        "id": p.id,
        "name": p.name,
        "slug": p.slug,
        "description": p.description,
        "specifications": specs,
        "category_id": p.category_id,
        "category_name": p.category.name if p.category else "",
        "unit_label": p.unit_label,
        "selling_price": p.selling_price,
        "original_price": p.original_price,
        "discount_percent": p.discount_percent,
        "stock_quantity": inv.stock_quantity if inv else 0,
        "low_stock_threshold": inv.low_stock_threshold if inv else 10,
        "is_available": inv.is_available if inv else False,
        "is_active": p.is_active,
        "admin_approved": p.admin_approved,
        "is_featured": p.is_featured,
        "is_popular": p.is_popular,
        "is_daily_offer": p.is_daily_offer,
        "is_recommended": p.is_recommended,
        "images": imgs,
        "primary_image": imgs[0] if imgs else None,
        "updated_at": p.updated_at,
    }


@router.get("/dashboard")
def get_seller_dashboard(seller: Seller = Depends(get_current_seller), db: Session = Depends(get_db)):
    products = (
        db.query(Product)
        .options(joinedload(Product.inventory), joinedload(Product.category), joinedload(Product.images))
        .filter(Product.seller_id == seller.id)
        .all()
    )
    seller_items = (
        db.query(OrderItem)
        .options(joinedload(OrderItem.order))
        .filter(OrderItem.seller_id == seller.id)
        .all()
    )

    orders_by_id = {}
    total_sales = 0.0
    for it in seller_items:
        o = it.order
        if not o:
            continue
        orders_by_id[o.id] = o
        if o.status != "Cancelled":
            total_sales += it.subtotal

    pending_statuses = {"Order Placed", "Seller Confirmed", "Preparing Order", "Packed", "Out for Delivery"}
    pending_orders = sum(1 for o in orders_by_id.values() if o.status in pending_statuses)
    completed_orders = sum(1 for o in orders_by_id.values() if o.status == "Delivered")

    low_stock = [
        _serialize_seller_product(p)
        for p in products
        if p.inventory and p.inventory.stock_quantity <= p.inventory.low_stock_threshold
    ]

    return {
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
        "stats": {
            "total_products": len(products),
            "total_orders": len(orders_by_id),
            "pending_orders": pending_orders,
            "completed_orders": completed_orders,
            "total_sales": round(total_sales, 2),
            "low_stock_count": len(low_stock),
        },
        "low_stock_products": low_stock,
    }


@router.get("/products")
def list_seller_products(seller: Seller = Depends(get_current_seller), db: Session = Depends(get_db)):
    products = (
        db.query(Product)
        .options(joinedload(Product.inventory), joinedload(Product.category), joinedload(Product.images))
        .filter(Product.seller_id == seller.id)
        .order_by(Product.id.desc())
        .all()
    )
    return {"products": [_serialize_seller_product(p) for p in products]}


@router.post("/products/upload-image")
async def upload_product_image(
    file: UploadFile = File(...),
    seller: Seller = Depends(get_approved_seller),
):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type. Allowed: {', '.join(ALLOWED_IMAGE_EXTS)}")

    content = await file.read()
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(status_code=400, detail=f"Image exceeds max size of {settings.MAX_UPLOAD_MB} MB.")

    prod_dir = settings.UPLOAD_DIR / "products"
    prod_dir.mkdir(parents=True, exist_ok=True)
    filename = f"s{seller.id}_{secrets.token_hex(8)}{ext}"
    (prod_dir / filename).write_bytes(content)
    return {"image_url": f"/uploads/products/{filename}"}


@router.post("/products", status_code=status.HTTP_201_CREATED)
def create_seller_product(
    payload: ProductCreateRequest,
    seller: Seller = Depends(get_approved_seller),
    db: Session = Depends(get_db),
):
    category = db.query(Category).filter(Category.id == payload.category_id, Category.is_active.is_(True)).first()
    if not category:
        raise HTTPException(status_code=404, detail="Selected category not found.")

    if payload.original_price < payload.selling_price:
        raise HTTPException(status_code=400, detail="Original price (MRP) cannot be less than selling price.")

    disc = round(((payload.original_price - payload.selling_price) / payload.original_price) * 100)
    prod = Product(
        seller_id=seller.id,
        category_id=category.id,
        name=payload.name.strip(),
        slug=_slugify(payload.name),
        description=payload.description.strip(),
        specifications=json.dumps(payload.specifications or {}),
        unit_label=payload.unit_label.strip(),
        selling_price=round(payload.selling_price, 2),
        original_price=round(payload.original_price, 2),
        discount_percent=max(0, disc),
        is_featured=payload.is_featured,
        is_popular=payload.is_popular,
        is_daily_offer=payload.is_daily_offer,
        is_recommended=payload.is_recommended,
        is_active=payload.is_active,
        admin_approved=True,
    )
    db.add(prod)
    db.flush()

    imgs = payload.image_urls or [f"/uploads/seed/cat-{category.slug}.svg"]
    for idx, url in enumerate(imgs):
        db.add(ProductImage(product_id=prod.id, image_url=url.strip(), is_primary=(idx == 0), sort_order=idx))

    db.add(
        Inventory(
            product_id=prod.id,
            stock_quantity=payload.stock_quantity,
            low_stock_threshold=payload.low_stock_threshold,
            is_available=payload.is_available and payload.stock_quantity > 0,
        )
    )
    db.commit()

    prod = (
        db.query(Product)
        .options(joinedload(Product.inventory), joinedload(Product.category), joinedload(Product.images))
        .filter(Product.id == prod.id)
        .first()
    )
    broadcaster.publish("product_updated", {"action": "created", "product_id": prod.id, "seller_id": seller.id})
    return {"product": _serialize_seller_product(prod)}


@router.put("/products/{product_id}")
def update_seller_product(
    product_id: int,
    payload: ProductUpdateRequest,
    seller: Seller = Depends(get_approved_seller),
    db: Session = Depends(get_db),
):
    prod = (
        db.query(Product)
        .options(joinedload(Product.inventory), joinedload(Product.images), joinedload(Product.category))
        .filter(Product.id == product_id, Product.seller_id == seller.id)
        .first()
    )
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found in your catalog.")

    if payload.category_id is not None:
        cat = db.query(Category).filter(Category.id == payload.category_id).first()
        if not cat:
            raise HTTPException(status_code=404, detail="Category not found.")
        prod.category_id = payload.category_id
    if payload.name is not None:
        prod.name = payload.name.strip()
    if payload.description is not None:
        prod.description = payload.description.strip()
    if payload.specifications is not None:
        prod.specifications = json.dumps(payload.specifications)
    if payload.unit_label is not None:
        prod.unit_label = payload.unit_label.strip()
    if payload.selling_price is not None:
        prod.selling_price = round(payload.selling_price, 2)
    if payload.original_price is not None:
        prod.original_price = round(payload.original_price, 2)
    if prod.original_price < prod.selling_price:
        raise HTTPException(status_code=400, detail="Original price cannot be less than selling price.")
    prod.discount_percent = max(0, round(((prod.original_price - prod.selling_price) / prod.original_price) * 100))

    for flag in ("is_active", "is_featured", "is_popular", "is_daily_offer", "is_recommended"):
        val = getattr(payload, flag)
        if val is not None:
            setattr(prod, flag, val)

    if prod.inventory:
        if payload.stock_quantity is not None:
            prod.inventory.stock_quantity = payload.stock_quantity
        if payload.low_stock_threshold is not None:
            prod.inventory.low_stock_threshold = payload.low_stock_threshold
        if payload.is_available is not None:
            prod.inventory.is_available = payload.is_available

    if payload.image_urls is not None and len(payload.image_urls) > 0:
        db.query(ProductImage).filter(ProductImage.product_id == prod.id).delete()
        for idx, url in enumerate(payload.image_urls):
            db.add(ProductImage(product_id=prod.id, image_url=url.strip(), is_primary=(idx == 0), sort_order=idx))

    db.commit()
    db.refresh(prod)
    broadcaster.publish("product_updated", {"action": "updated", "product_id": prod.id, "seller_id": seller.id})
    return {"product": _serialize_seller_product(prod)}


@router.patch("/products/{product_id}/inventory")
def update_seller_inventory(
    product_id: int,
    payload: InventoryUpdateRequest,
    seller: Seller = Depends(get_approved_seller),
    db: Session = Depends(get_db),
):
    prod = (
        db.query(Product)
        .options(joinedload(Product.inventory))
        .filter(Product.id == product_id, Product.seller_id == seller.id)
        .first()
    )
    if not prod or not prod.inventory:
        raise HTTPException(status_code=404, detail="Product not found.")

    if payload.stock_quantity is not None:
        prod.inventory.stock_quantity = payload.stock_quantity
        if payload.stock_quantity == 0:
            prod.inventory.is_available = False
        elif payload.is_available is None:
            prod.inventory.is_available = True
    if payload.is_available is not None:
        prod.inventory.is_available = payload.is_available

    db.commit()
    broadcaster.publish("inventory_updated", {"product_id": prod.id, "stock": prod.inventory.stock_quantity})
    return {
        "product_id": prod.id,
        "stock_quantity": prod.inventory.stock_quantity,
        "is_available": prod.inventory.is_available,
    }


@router.delete("/products/{product_id}")
def delete_seller_product(
    product_id: int,
    seller: Seller = Depends(get_approved_seller),
    db: Session = Depends(get_db),
):
    prod = db.query(Product).filter(Product.id == product_id, Product.seller_id == seller.id).first()
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found.")

    has_orders = db.query(OrderItem).filter(OrderItem.product_id == prod.id).first() is not None
    if has_orders:
        prod.is_active = False
        db.commit()
        broadcaster.publish("product_updated", {"action": "deactivated", "product_id": prod.id})
        return {"message": "Product has existing orders and has been deactivated."}

    db.delete(prod)
    db.commit()
    broadcaster.publish("product_updated", {"action": "deleted", "product_id": product_id})
    return {"message": "Product deleted."}


# --- Service Areas ---
@router.get("/service-areas")
def list_service_areas(seller: Seller = Depends(get_current_seller), db: Session = Depends(get_db)):
    areas = db.query(SellerServiceArea).filter(SellerServiceArea.seller_id == seller.id).all()
    return {"service_areas": areas}


@router.post("/service-areas", status_code=status.HTTP_201_CREATED)
def add_service_area(
    payload: ServiceAreaCreateRequest,
    seller: Seller = Depends(get_approved_seller),
    db: Session = Depends(get_db),
):
    pin = validate_pincode(payload.pincode)
    existing = (
        db.query(SellerServiceArea)
        .filter(SellerServiceArea.seller_id == seller.id, SellerServiceArea.pincode == pin)
        .first()
    )
    if existing:
        existing.city = payload.city.strip()
        existing.locality = payload.locality.strip()
        existing.is_active = True
        db.commit()
        return {"service_area": existing}

    area = SellerServiceArea(
        seller_id=seller.id,
        pincode=pin,
        city=payload.city.strip(),
        locality=payload.locality.strip(),
        is_active=True,
    )
    db.add(area)
    db.commit()
    db.refresh(area)
    return {"service_area": area}


@router.delete("/service-areas/{area_id}")
def delete_service_area(
    area_id: int,
    seller: Seller = Depends(get_approved_seller),
    db: Session = Depends(get_db),
):
    area = (
        db.query(SellerServiceArea)
        .filter(SellerServiceArea.id == area_id, SellerServiceArea.seller_id == seller.id)
        .first()
    )
    if not area:
        raise HTTPException(status_code=404, detail="Service area not found.")
    db.delete(area)
    db.commit()
    return {"message": "Service area removed."}


# --- Seller Orders ---
@router.get("/orders")
def list_seller_orders(seller: Seller = Depends(get_current_seller), db: Session = Depends(get_db)):
    items = (
        db.query(OrderItem)
        .options(
            joinedload(OrderItem.order).joinedload(Order.delivery_info),
            joinedload(OrderItem.order).joinedload(Order.payment),
            joinedload(OrderItem.order).joinedload(Order.customer),
        )
        .filter(OrderItem.seller_id == seller.id)
        .order_by(OrderItem.id.desc())
        .all()
    )

    grouped = {}
    for it in items:
        o = it.order
        if not o:
            continue
        if o.id not in grouped:
            grouped[o.id] = {
                "order_id": o.id,
                "order_number": o.order_number,
                "status": o.status,
                "created_at": o.created_at,
                "updated_at": o.updated_at,
                "customer_name": (o.delivery_info.full_name if o.delivery_info else None) or (o.customer.name if o.customer else "Customer"),
                "delivery_address": {
                    "locality": o.delivery_info.locality,
                    "city": o.delivery_info.city,
                    "state": o.delivery_info.state,
                    "pincode": o.delivery_info.pincode,
                    "address_line1": o.delivery_info.address_line1,
                    "phone": o.delivery_info.phone,
                    "delivery_note": o.delivery_info.delivery_note,
                }
                if o.delivery_info
                else None,
                "payment": {
                    "method": o.payment.method,
                    "status": o.payment.status,
                }
                if o.payment
                else None,
                "seller_subtotal": 0.0,
                "items": [],
            }
        grouped[o.id]["seller_subtotal"] = round(grouped[o.id]["seller_subtotal"] + it.subtotal, 2)
        grouped[o.id]["items"].append({
            "id": it.id,
            "product_id": it.product_id,
            "product_name": it.product_name,
            "unit_label": it.unit_label,
            "quantity": it.quantity,
            "unit_price": it.unit_price,
            "subtotal": it.subtotal,
            "item_status": it.item_status,
            "image_url": it.image_url,
        })

    return {"orders": list(grouped.values())}


@router.patch("/orders/{order_id}/status")
def update_seller_order_status(
    order_id: int,
    payload: SellerOrderStatusUpdate,
    seller: Seller = Depends(get_approved_seller),
    db: Session = Depends(get_db),
):
    if payload.status not in SELLER_ORDER_STATUSES:
        raise HTTPException(status_code=400, detail=f"Invalid order status. Allowed: {', '.join(SELLER_ORDER_STATUSES)}")

    order = (
        db.query(Order)
        .options(joinedload(Order.items), joinedload(Order.payment))
        .filter(Order.id == order_id)
        .first()
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")

    seller_items = [it for it in order.items if it.seller_id == seller.id]
    if not seller_items:
        raise HTTPException(status_code=403, detail="You do not have fulfillment items in this order.")

    if order.status in {"Delivered", "Cancelled"}:
        raise HTTPException(status_code=400, detail=f"Order is already '{order.status}' and cannot be changed.")

    if payload.status == "Cancelled":
        if order.status not in {"Order Placed", "Seller Confirmed"}:
            raise HTTPException(status_code=400, detail="Order can only be rejected before preparation.")
        order.status = "Cancelled"
        order.cancellation_reason = payload.reason or f"Rejected by {seller.business_name}"
        for it in order.items:
            it.item_status = "Cancelled"
            db.execute(
                update(Inventory)
                .where(Inventory.product_id == it.product_id)
                .values(stock_quantity=Inventory.stock_quantity + it.quantity)
            )
        if order.payment and order.payment.status == "Paid":
            order.payment.status = "Refunded"
    else:
        for it in seller_items:
            it.item_status = payload.status
        order.status = payload.status
        if payload.status == "Delivered" and order.payment and order.payment.gateway == "cod":
            order.payment.status = "Paid"

    db.add(
        Notification(
            recipient_role="customer",
            recipient_id=order.customer_id,
            title=f"Order {order.order_number} Update",
            message=f"Your order status is now '{order.status}'.",
            event_type="order_updated",
        )
    )
    db.commit()

    broadcaster.publish("order_updated", {"order_id": order.id, "order_number": order.order_number, "status": order.status})
    return {"order_id": order.id, "order_number": order.order_number, "status": order.status}


@router.get("/notifications")
def get_seller_notifications(seller: Seller = Depends(get_current_seller), db: Session = Depends(get_db)):
    notes = (
        db.query(Notification)
        .filter(Notification.recipient_role == "seller", Notification.recipient_id == seller.id)
        .order_by(Notification.id.desc())
        .limit(30)
        .all()
    )
    return {"notifications": notes}
