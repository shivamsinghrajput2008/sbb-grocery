import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from backend.database import get_db
from backend.models import (
    Banner,
    Category,
    Inventory,
    PlatformSetting,
    Product,
    Seller,
    SellerServiceArea,
)
from backend.security import validate_pincode

router = APIRouter(prefix="/api/catalog", tags=["Catalog"])


def serialize_product(p: Product, serviceable_seller_ids: Optional[set[int]] = None) -> dict:
    inv = p.inventory
    stock = inv.stock_quantity if inv else 0
    is_available = bool(inv and inv.is_available and stock > 0 and p.is_active and p.admin_approved)
    deliverable = True if serviceable_seller_ids is None else (p.seller_id in serviceable_seller_ids)
    images = [img.image_url for img in sorted(p.images, key=lambda i: (not i.is_primary, i.sort_order))]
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
        "unit_label": p.unit_label,
        "selling_price": p.selling_price,
        "original_price": p.original_price,
        "discount_percent": p.discount_percent,
        "category_id": p.category_id,
        "category_name": p.category.name if p.category else "",
        "category_slug": p.category.slug if p.category else "",
        "seller_id": p.seller_id,
        "seller_name": p.seller.business_name if p.seller else "",
        "seller_city": p.seller.city if p.seller else "",
        "stock_quantity": stock,
        "is_available": is_available,
        "deliverable": deliverable,
        "is_featured": p.is_featured,
        "is_popular": p.is_popular,
        "is_daily_offer": p.is_daily_offer,
        "is_recommended": p.is_recommended,
        "primary_image": images[0] if images else None,
        "images": images,
    }


def _serviceable_seller_ids_for_pincode(db: Session, pincode: Optional[str]) -> Optional[set[int]]:
    if not pincode:
        return None
    pin = validate_pincode(pincode)
    rows = (
        db.query(SellerServiceArea.seller_id)
        .join(Seller, Seller.id == SellerServiceArea.seller_id)
        .filter(
            SellerServiceArea.pincode == pin,
            SellerServiceArea.is_active.is_(True),
            Seller.approval_status == "approved",
            Seller.is_active.is_(True),
        )
        .all()
    )
    return {r[0] for r in rows}


def _base_product_query(db: Session):
    return (
        db.query(Product)
        .join(Seller, Seller.id == Product.seller_id)
        .join(Category, Category.id == Product.category_id)
        .options(
            joinedload(Product.images),
            joinedload(Product.inventory),
            joinedload(Product.category),
            joinedload(Product.seller),
        )
        .filter(
            Product.is_active.is_(True),
            Product.admin_approved.is_(True),
            Seller.approval_status == "approved",
            Seller.is_active.is_(True),
            Category.is_active.is_(True),
        )
    )


@router.get("/check-pincode/{pincode}")
def check_pincode(pincode: str, db: Session = Depends(get_db)):
    pin = validate_pincode(pincode)
    areas = (
        db.query(SellerServiceArea)
        .join(Seller, Seller.id == SellerServiceArea.seller_id)
        .filter(
            SellerServiceArea.pincode == pin,
            SellerServiceArea.is_active.is_(True),
            Seller.approval_status == "approved",
            Seller.is_active.is_(True),
        )
        .all()
    )
    fee_row = db.query(PlatformSetting).filter(PlatformSetting.key == "delivery_fee").first()
    thresh_row = db.query(PlatformSetting).filter(PlatformSetting.key == "free_delivery_threshold").first()

    return {
        "pincode": pin,
        "serviceable": len(areas) > 0,
        "seller_count": len({a.seller_id for a in areas}),
        "city": areas[0].city if areas else None,
        "locality": areas[0].locality if areas else None,
        "delivery_fee": float(fee_row.value) if fee_row else 29.0,
        "free_delivery_threshold": float(thresh_row.value) if thresh_row else 299.0,
        "message": (
            f"Delivery available in {areas[0].locality}, {areas[0].city} ({pin})."
            if areas
            else f"Sorry, no active sellers currently deliver to PIN {pin}."
        ),
    }


@router.get("/categories")
def list_categories(db: Session = Depends(get_db)):
    cats = db.query(Category).filter(Category.is_active.is_(True)).order_by(Category.display_order.asc()).all()
    return {
        "categories": [
            {
                "id": c.id,
                "name": c.name,
                "slug": c.slug,
                "description": c.description,
                "icon_emoji": c.icon_emoji,
                "image_url": c.image_url,
            }
            for c in cats
        ]
    }


@router.get("/home")
def get_home_catalog(pincode: Optional[str] = None, db: Session = Depends(get_db)):
    serviceable_ids = _serviceable_seller_ids_for_pincode(db, pincode)
    banners = db.query(Banner).filter(Banner.is_active.is_(True)).order_by(Banner.display_order.asc()).all()
    categories = db.query(Category).filter(Category.is_active.is_(True)).order_by(Category.display_order.asc()).all()
    all_products = _base_product_query(db).order_by(Product.id.desc()).all()

    serialized = [serialize_product(p, serviceable_ids) for p in all_products]

    return {
        "pincode": pincode,
        "banners": [
            {
                "id": b.id,
                "title": b.title,
                "subtitle": b.subtitle,
                "badge_text": b.badge_text,
                "cta_text": b.cta_text,
                "target_category_slug": b.target_category_slug,
                "bg_gradient": b.bg_gradient,
            }
            for b in banners
        ],
        "categories": [
            {
                "id": c.id,
                "name": c.name,
                "slug": c.slug,
                "icon_emoji": c.icon_emoji,
                "image_url": c.image_url,
            }
            for c in categories
        ],
        "featured_products": [p for p in serialized if p["is_featured"]][:12],
        "popular_products": [p for p in serialized if p["is_popular"]][:12],
        "daily_offers": [p for p in serialized if p["is_daily_offer"]][:12],
        "recommended_products": [p for p in serialized if p["is_recommended"]][:12],
        "all_products": serialized,
    }


@router.get("/products")
def search_products(
    q: Optional[str] = None,
    category_slug: Optional[str] = None,
    section: Optional[str] = None,
    pincode: Optional[str] = None,
    sort: str = Query("relevance"),
    only_deliverable: bool = False,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
):
    serviceable_ids = _serviceable_seller_ids_for_pincode(db, pincode)
    query = _base_product_query(db)

    if q:
        term = f"%{q.strip()}%"
        query = query.filter(or_(Product.name.ilike(term), Product.description.ilike(term), Category.name.ilike(term)))

    if category_slug:
        query = query.filter(Category.slug == category_slug)

    if section == "featured":
        query = query.filter(Product.is_featured.is_(True))
    elif section == "popular":
        query = query.filter(Product.is_popular.is_(True))
    elif section == "daily_offer":
        query = query.filter(Product.is_daily_offer.is_(True))
    elif section == "recommended":
        query = query.filter(Product.is_recommended.is_(True))

    if only_deliverable and serviceable_ids is not None:
        if not serviceable_ids:
            return {"total": 0, "products": []}
        query = query.filter(Product.seller_id.in_(serviceable_ids))

    if sort == "price_asc":
        query = query.order_by(Product.selling_price.asc())
    elif sort == "price_desc":
        query = query.order_by(Product.selling_price.desc())
    elif sort == "discount":
        query = query.order_by(Product.discount_percent.desc())
    else:
        query = query.order_by(Product.id.desc())

    total = query.count()
    items = query.offset(offset).limit(limit).all()
    return {
        "total": total,
        "products": [serialize_product(p, serviceable_ids) for p in items],
    }


@router.get("/products/{product_id}")
def get_product_detail(product_id: int, pincode: Optional[str] = None, db: Session = Depends(get_db)):
    serviceable_ids = _serviceable_seller_ids_for_pincode(db, pincode)
    product = _base_product_query(db).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=404, detail="Product not found or unavailable.")

    related = (
        _base_product_query(db)
        .filter(Product.category_id == product.category_id, Product.id != product.id)
        .limit(6)
        .all()
    )

    return {
        "product": serialize_product(product, serviceable_ids),
        "related_products": [serialize_product(r, serviceable_ids) for r in related],
    }
