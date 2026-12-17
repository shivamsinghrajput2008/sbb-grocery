import json
from pathlib import Path
from typing import List

from sqlalchemy.orm import Session

from backend.config import settings
from backend.models import (
    Administrator,
    Banner,
    Category,
    Coupon,
    Inventory,
    PlatformSetting,
    Product,
    ProductImage,
    Seller,
    SellerServiceArea,
)
from backend.security import hash_password


def _ensure_svg_image(filename: str, emoji: str, title: str, bg_hex: str, accent_hex: str) -> str:
    seed_dir = settings.UPLOAD_DIR / "seed"
    seed_dir.mkdir(parents=True, exist_ok=True)
    file_path = seed_dir / filename
    if not file_path.exists():
        safe_title = title.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="480" height="480" viewBox="0 0 480 480">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="{bg_hex}"/>
      <stop offset="100%" stop-color="{accent_hex}"/>
    </linearGradient>
  </defs>
  <rect width="480" height="480" rx="36" fill="url(#g)"/>
  <circle cx="240" cy="200" r="118" fill="rgba(255,255,255,0.65)"/>
  <text x="240" y="232" font-size="112" text-anchor="middle" font-family="Segoe UI Emoji, Apple Color Emoji, Noto Color Emoji, sans-serif">{emoji}</text>
  <rect x="44" y="356" width="392" height="72" rx="18" fill="rgba(255,255,255,0.88)"/>
  <text x="240" y="400" font-size="22" font-weight="700" fill="#0F172A" text-anchor="middle" font-family="Inter, Segoe UI, sans-serif">{safe_title[:28]}</text>
</svg>'''
        file_path.write_text(svg, encoding="utf-8")
    return f"/uploads/seed/{filename}"


def seed_database(db: Session) -> None:
    # 1. Super Admin
    admin = db.query(Administrator).filter(Administrator.email == settings.ADMIN_EMAIL).first()
    if not admin:
        admin = Administrator(
            name="ZestBasket Super Admin",
            email=settings.ADMIN_EMAIL,
            password_hash=hash_password(settings.ADMIN_PASSWORD),
            role="super_admin",
            is_active=True,
        )
        db.add(admin)
        db.flush()

    # 2. Platform Settings
    default_settings = [
        ("delivery_fee", "29", "Standard delivery charge in INR"),
        ("free_delivery_threshold", "299", "Cart subtotal above which delivery is free (INR)"),
        ("support_phone", "+91 1800-120-9378", "Customer support toll-free number"),
        ("support_email", "care@zestbasket.in", "Customer support email"),
        ("platform_name", "ZestBasket", "Brand display name"),
    ]
    for key, val, desc in default_settings:
        if not db.query(PlatformSetting).filter(PlatformSetting.key == key).first():
            db.add(PlatformSetting(key=key, value=val, description=desc))

    # 3. Categories (all 11 required)
    categories_data = [
        ("Fruits and Vegetables", "fruits-and-vegetables", "Fresh farm-picked fruits, leafy greens & seasonal veggies", "🥦", 1),
        ("Dairy, Bread and Eggs", "dairy-bread-and-eggs", "Farm-fresh milk, curd, paneer, artisan bread & eggs", "🥛", 2),
        ("Rice, Atta and Dal", "rice-atta-and-dal", "Staples, basmati rice, whole wheat atta, pulses & grains", "🌾", 3),
        ("Snacks and Biscuits", "snacks-and-biscuits", "Namkeen, chips, cookies, biscuits & evening munchies", "🍪", 4),
        ("Beverages", "beverages", "Tea, coffee, fruit juices, health drinks & soft drinks", "🧃", 5),
        ("Personal Care", "personal-care", "Bath & body, oral care, hair care & grooming essentials", "🧴", 6),
        ("Household Essentials", "household-essentials", "Detergents, dishwash, surface cleaners & paper goods", "🧹", 7),
        ("Electronics", "electronics", "Cables, chargers, LED bulbs, batteries & daily gadgets", "🔌", 8),
        ("Baby Care", "baby-care", "Diapers, baby wipes, gentle lotions & infant nutrition", "🍼", 9),
        ("Beauty Products", "beauty-products", "Skincare serums, moisturizers, lip balms & cosmetics", "💄", 10),
        ("Other Grocery Products", "other-grocery-products", "Spices, dry fruits, cooking oils, sauces & condiments", "🫙", 11),
    ]
    cat_map = {}
    for name, slug, desc, emoji, order in categories_data:
        cat = db.query(Category).filter(Category.slug == slug).first()
        if not cat:
            img_url = _ensure_svg_image(f"cat-{slug}.svg", emoji, name, "#ECFDF5", "#D1FAE5")
            cat = Category(
                name=name,
                slug=slug,
                description=desc,
                icon_emoji=emoji,
                image_url=img_url,
                display_order=order,
                is_active=True,
            )
            db.add(cat)
            db.flush()
        cat_map[slug] = cat

    # 4. Banners
    if db.query(Banner).count() == 0:
        banners = [
            Banner(
                title="Farm-Fresh Harvest at Your Doorstep",
                subtitle="Handpicked fruits, crisp vegetables & organic greens delivered from local hubs.",
                badge_text="FRESH DEALS • UP TO 35% OFF",
                cta_text="Shop Produce",
                target_category_slug="fruits-and-vegetables",
                bg_gradient="from-emerald-600 via-emerald-700 to-teal-800",
                display_order=1,
            ),
            Banner(
                title="Morning Breakfast & Dairy Essentials",
                subtitle="Fresh milk, creamy paneer, brown bread & farm eggs — restocked every morning.",
                badge_text="DAILY ESSENTIALS",
                cta_text="Explore Dairy",
                target_category_slug="dairy-bread-and-eggs",
                bg_gradient="from-amber-500 via-orange-500 to-rose-500",
                display_order=2,
            ),
            Banner(
                title="Monthly Ration & Pantry Super Savers",
                subtitle="Save big on Basmati Rice, Chakki Atta, Toor Dal & cold-pressed cooking oils.",
                badge_text="USE CODE: WELCOME50",
                cta_text="Stock Up Now",
                target_category_slug="rice-atta-and-dal",
                bg_gradient="from-slate-800 via-slate-900 to-emerald-950",
                display_order=3,
            ),
        ]
        db.add_all(banners)

    # 5. Coupons
    if db.query(Coupon).count() == 0:
        db.add_all([
            Coupon(
                code="WELCOME50",
                description="Flat ₹50 off on orders above ₹399",
                discount_type="flat",
                discount_value=50,
                min_order_amount=399,
                max_discount=50,
                is_active=True,
            ),
            Coupon(
                code="FRESH10",
                description="10% off up to ₹120 on orders above ₹499",
                discount_type="percent",
                discount_value=10,
                min_order_amount=499,
                max_discount=120,
                is_active=True,
            ),
        ])

    # 6. Sample Approved Sellers (for development & testing)
    seller1 = db.query(Seller).filter(Seller.email == "seller1@zestbasket.in").first()
    if not seller1:
        seller1 = Seller(
            business_name="FreshHarvest Mart (Sample Seller)",
            owner_name="Rohan Deshmukh",
            email="seller1@zestbasket.in",
            phone="+919820011223",
            password_hash=hash_password("Seller@1234"),
            gst_number="29AABCU9603R1ZM",
            fssai_license="11223344556677",
            store_address="42, Indiranagar 100ft Road",
            city="Bengaluru",
            state="Karnataka",
            pincode="560038",
            approval_status="approved",
            is_active=True,
        )
        db.add(seller1)
        db.flush()
        for pin, city, loc in [
            ("560001", "Bengaluru", "MG Road"),
            ("560034", "Bengaluru", "Koramangala"),
            ("560038", "Bengaluru", "Indiranagar"),
            ("400001", "Mumbai", "Fort"),
            ("110001", "New Delhi", "Connaught Place"),
        ]:
            db.add(SellerServiceArea(seller_id=seller1.id, pincode=pin, city=city, locality=loc, is_active=True))

    seller2 = db.query(Seller).filter(Seller.email == "seller2@zestbasket.in").first()
    if not seller2:
        seller2 = Seller(
            business_name="DailyNeeds Express (Sample Seller)",
            owner_name="Priya Nair",
            email="seller2@zestbasket.in",
            phone="+919820099887",
            password_hash=hash_password("Seller@1234"),
            gst_number="27AABCU9603R1ZN",
            fssai_license="22334455667788",
            store_address="18, Linking Road, Bandra West",
            city="Mumbai",
            state="Maharashtra",
            pincode="400050",
            approval_status="approved",
            is_active=True,
        )
        db.add(seller2)
        db.flush()
        for pin, city, loc in [
            ("400001", "Mumbai", "Fort"),
            ("400050", "Mumbai", "Bandra West"),
            ("411001", "Pune", "Camp"),
            ("560001", "Bengaluru", "MG Road"),
            ("110001", "New Delhi", "Connaught Place"),
        ]:
            db.add(SellerServiceArea(seller_id=seller2.id, pincode=pin, city=city, locality=loc, is_active=True))

    db.flush()

    # 7. Sample Products across all 11 categories
    if db.query(Product).count() == 0:
        sample_products = [
            # (seller, cat_slug, name, slug, desc, unit, price, mrp, emoji, bg, accent, stock, featured, popular, daily, rec, specs)
            (seller1, "fruits-and-vegetables", "Organic Shimla Apples", "organic-shimla-apples", "Crisp, naturally sweet Shimla apples handpicked from Himalayan orchards.", "1 kg", 169, 220, "🍎", "#FEF2F2", "#FECACA", 45, True, True, True, False, {"Origin": "Himachal Pradesh", "Shelf Life": "7 Days", "Type": "Organic"}),
            (seller1, "fruits-and-vegetables", "Fresh Robusta Bananas", "fresh-robusta-bananas", "Naturally ripened potassium-rich bananas, ideal for smoothies and snacks.", "6 pcs", 42, 55, "🍌", "#FEFCE8", "#FEF08A", 80, False, True, True, True, {"Origin": "Tamil Nadu", "Ripeness": "Ready to Eat"}),
            (seller1, "fruits-and-vegetables", "Farm Fresh Tomatoes", "farm-fresh-tomatoes", "Juicy red desi tomatoes sorted daily for curries, salads, and chutneys.", "500 g", 28, 40, "🍅", "#FFF1F2", "#FECDD3", 95, False, True, True, False, {"Grade": "A+", "Storage": "Cool & Dry"}),
            (seller1, "dairy-bread-and-eggs", "A2 Fresh Cow Milk", "a2-fresh-cow-milk", "Pure, pasteurized A2 cow milk with no preservatives.", "1 L", 76, 85, "🥛", "#F0F9FF", "#BAE6FD", 60, True, True, False, True, {"Fat": "4.2%", "Packaging": "Tetra Pak", "Shelf Life": "48 Hours"}),
            (seller1, "dairy-bread-and-eggs", "Malai Fresh Paneer", "malai-fresh-paneer", "Soft, rich cottage cheese cubes ready for tikka or palak paneer.", "200 g", 89, 105, "🧀", "#FFFBEB", "#FDE68A", 38, True, False, True, True, {"Protein": "18g / 100g", "Storage": "Refrigerated"}),
            (seller2, "dairy-bread-and-eggs", "Whole Wheat Brown Bread", "whole-wheat-brown-bread", "100% whole wheat sandwich bread baked fresh without maida.", "400 g", 48, 55, "🍞", "#FEF3C7", "#FDE68A", 50, False, True, False, True, {"Ingredients": "Whole Wheat Flour", "Weight": "400 g"}),
            (seller1, "rice-atta-and-dal", "Royal Aged Basmati Rice", "royal-aged-basmati-rice", "2-year aged extra-long grain aromatic basmati rice for biryani and pulao.", "5 kg", 489, 625, "🍚", "#F8FAFC", "#E2E8F0", 30, True, True, True, False, {"Grain": "Extra Long", "Aging": "24 Months"}),
            (seller1, "rice-atta-and-dal", "Chakki Fresh Whole Wheat Atta", "chakki-fresh-whole-wheat-atta", "Stone-ground MP Sharbati wheat flour for soft rotis.", "5 kg", 239, 285, "🌾", "#FEF9C3", "#FDE047", 42, True, True, False, True, {"Wheat": "MP Sharbati", "Fiber": "High"}),
            (seller2, "rice-atta-and-dal", "Unpolished Toor Dal", "unpolished-toor-dal", "Protein-rich farm-sourced arhar/toor dal without artificial polish.", "1 kg", 165, 199, "🫘", "#FFFBEB", "#FCD34D", 55, False, False, True, True, {"Polished": "No", "Protein": "22%"}),
            (seller2, "snacks-and-biscuits", "Classic Salted Potato Chips", "classic-salted-potato-chips", "Crispy thin-sliced kettle-cooked potato chips with sea salt.", "150 g", 45, 55, "🥔", "#FEF3C7", "#FBBF24", 70, False, True, False, True, {"Flavor": "Sea Salt", "Trans Fat": "0g"}),
            (seller2, "snacks-and-biscuits", "Butter Crunch Cookies", "butter-crunch-cookies", "Rich golden-baked butter cookies with roasted cashew bits.", "250 g", 85, 110, "🍪", "#FFF7ED", "#FED7AA", 40, True, False, True, False, {"Allergen": "Wheat, Dairy, Nuts"}),
            (seller2, "beverages", "Assam Gold Leaf Tea", "assam-gold-leaf-tea", "Strong aromatic CTC + long-leaf Assam tea blend.", "500 g", 245, 295, "🍵", "#ECFDF5", "#A7F3D0", 35, True, True, False, True, {"Origin": "Upper Assam", "Strength": "Strong"}),
            (seller2, "beverages", "Cold Pressed Valencia Orange Juice", "valencia-orange-juice", "100% pure cold-pressed orange juice with zero added sugar.", "1 L", 149, 180, "🧃", "#FFF7ED", "#FDBA74", 28, False, True, True, False, {"Added Sugar": "0g", "Vitamin C": "100% RDA"}),
            (seller2, "personal-care", "Aloe & Neem Herbal Face Wash", "aloe-neem-face-wash", "Gentle soap-free daily cleanser for clear, hydrated skin.", "150 ml", 159, 199, "🧴", "#ECFDF5", "#6EE7B7", 44, False, False, True, True, {"Skin Type": "All Skin Types", "Paraben Free": "Yes"}),
            (seller2, "household-essentials", "Concentrated Liquid Detergent", "concentrated-liquid-detergent", "Tough stain removal for top & front load washing machines.", "2 L", 349, 440, "🧺", "#EFF6FF", "#BFDBFE", 32, True, True, True, False, {"Fragrance": "Fresh Lavender", "Loads": "40 Washes"}),
            (seller2, "household-essentials", "Lemon Sparkle Dishwash Gel", "lemon-sparkle-dishwash-gel", "Grease-cutting concentrated dishwash liquid gentle on hands.", "750 ml", 139, 175, "🍋", "#FEFCE8", "#FEF08A", 60, False, False, False, True, {"pH": "Balanced", "Scent": "Natural Lemon"}),
            (seller2, "electronics", "FastCharge 65W USB-C Cable", "fastcharge-65w-usbc-cable", "Braided 1.5m USB-C to USB-C fast charging and data cable.", "1 pc", 299, 499, "🔌", "#F1F5F9", "#CBD5E1", 25, False, True, True, False, {"Length": "1.5 m", "Power": "65W PD", "Warranty": "6 Months"}),
            (seller2, "electronics", "9W Cool Daylight LED Bulb (Pack of 2)", "9w-led-bulb-pack-2", "Energy-efficient B22 LED bulbs with surge protection.", "2 pcs", 179, 250, "💡", "#FEF9C3", "#FDE047", 40, False, False, True, True, {"Wattage": "9W", "Color": "6500K Daylight"}),
            (seller1, "baby-care", "Ultra-Soft Baby Diapers (M)", "ultra-soft-baby-diapers-m", "12-hour absorption breathable diapers for babies 7-12 kg.", "42 pcs", 499, 649, "👶", "#EFF6FF", "#DBEAFE", 22, True, True, False, True, {"Size": "Medium (7-12 kg)", "Dermatologically Tested": "Yes"}),
            (seller2, "beauty-products", "Vitamin C Glow Day Serum", "vitamin-c-glow-serum", "10% Vitamin C + Hyaluronic Acid serum for radiant even-toned skin.", "30 ml", 399, 549, "✨", "#FFFBEB", "#FDE68A", 18, True, False, True, True, {"Active": "10% Vitamin C", "Cruelty Free": "Yes"}),
            (seller1, "other-grocery-products", "Cold-Pressed Groundnut Oil", "cold-pressed-groundnut-oil", "Wood-pressed unrefined peanut oil with rich nutty aroma.", "1 L", 265, 320, "🫙", "#FEF3C7", "#FDE68A", 36, False, True, False, True, {"Extraction": "Wood Pressed", "Cholesterol": "0mg"}),
            (seller1, "other-grocery-products", "California Whole Almonds", "california-whole-almonds", "Crunchy premium grade raw almonds packed hygienically.", "250 g", 239, 299, "🌰", "#FFF7ED", "#FED7AA", 50, True, True, True, False, {"Grade": "Nonpareil", "Origin": "California"}),
        ]

        for (
            seller,
            cat_slug,
            name,
            slug,
            desc,
            unit,
            price,
            mrp,
            emoji,
            bg,
            accent,
            stock,
            featured,
            popular,
            daily,
            rec,
            specs,
        ) in sample_products:
            disc = max(0, round(((mrp - price) / mrp) * 100)) if mrp > price else 0
            prod = Product(
                seller_id=seller.id,
                category_id=cat_map[cat_slug].id,
                name=name,
                slug=slug,
                description=desc,
                specifications=json.dumps(specs),
                unit_label=unit,
                selling_price=float(price),
                original_price=float(mrp),
                discount_percent=disc,
                is_featured=featured,
                is_popular=popular,
                is_daily_offer=daily,
                is_recommended=rec,
                is_active=True,
                admin_approved=True,
            )
            db.add(prod)
            db.flush()

            img1 = _ensure_svg_image(f"prod-{slug}-1.svg", emoji, name, bg, accent)
            img2 = _ensure_svg_image(f"prod-{slug}-2.svg", emoji, f"{name} ({unit})", accent, bg)
            db.add_all([
                ProductImage(product_id=prod.id, image_url=img1, is_primary=True, sort_order=0),
                ProductImage(product_id=prod.id, image_url=img2, is_primary=False, sort_order=1),
            ])
            db.add(
                Inventory(
                    product_id=prod.id,
                    stock_quantity=stock,
                    low_stock_threshold=10,
                    is_available=stock > 0,
                )
            )

    db.commit()
