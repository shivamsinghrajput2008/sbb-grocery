import os
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Use an isolated temporary SQLite DB for tests
_tmp_db = Path(tempfile.gettempdir()) / "zestbasket_test.db"
if _tmp_db.exists():
    _tmp_db.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.as_posix()}"
os.environ["APP_ENV"] = "development"
os.environ["FIREBASE_WEB_API_KEY"] = ""
os.environ["RAZORPAY_KEY_ID"] = ""
os.environ["RAZORPAY_KEY_SECRET"] = ""

from backend.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_complete_ecommerce_lifecycle(client: TestClient):
    # 0. Health & Web Pages
    assert client.get("/api/health").status_code == 200
    assert client.get("/").status_code == 200
    assert client.get("/seller").status_code == 200
    assert client.get("/admin").status_code == 200

    # 1. Register a new seller
    reg_res = client.post(
        "/api/auth/seller/register",
        json={
            "business_name": "GreenLeaf Organics",
            "owner_name": "Ananya Sharma",
            "email": "ananya@greenleaf.in",
            "phone": "9876501234",
            "password": "StrongPassword123",
            "store_address": "12 MG Road",
            "city": "Bengaluru",
            "state": "Karnataka",
            "pincode": "560001",
        },
    )
    assert reg_res.status_code == 201
    seller_id = reg_res.json()["seller"]["id"]
    assert reg_res.json()["seller"]["approval_status"] == "pending"

    # Login as pending seller & verify they cannot add products yet
    s_login = client.post(
        "/api/auth/seller/login",
        json={"email": "ananya@greenleaf.in", "password": "StrongPassword123"},
    )
    assert s_login.status_code == 200
    seller_token = s_login.json()["access_token"]
    seller_headers = {"Authorization": f"Bearer {seller_token}"}

    cats = client.get("/api/catalog/categories").json()["categories"]
    assert len(cats) == 11
    cat_id = cats[0]["id"]

    blocked_prod = client.post(
        "/api/seller/products",
        headers=seller_headers,
        json={
            "category_id": cat_id,
            "name": "Pending Seller Spinach",
            "description": "Fresh organic spinach",
            "unit_label": "250 g",
            "selling_price": 35,
            "original_price": 45,
            "stock_quantity": 10,
        },
    )
    assert blocked_prod.status_code == 403

    # 2. Approve seller through Admin
    admin_login = client.post(
        "/api/auth/admin/login",
        json={"email": "admin@zestbasket.in", "password": "Admin@ZestBasket2026"},
    )
    assert admin_login.status_code == 200
    admin_headers = {"Authorization": f"Bearer {admin_login.json()['access_token']}"}

    approve_res = client.patch(
        f"/api/admin/sellers/{seller_id}/approval",
        headers=admin_headers,
        json={"approval_status": "approved"},
    )
    assert approve_res.status_code == 200
    assert approve_res.json()["approval_status"] == "approved"

    # 3 & 4. Add a new product as approved seller
    add_prod = client.post(
        "/api/seller/products",
        headers=seller_headers,
        json={
            "category_id": cat_id,
            "name": "Himalayan Pink Salt",
            "description": "Pure unrefined rock salt",
            "unit_label": "1 kg",
            "selling_price": 99,
            "original_price": 140,
            "stock_quantity": 5,
            "is_featured": True,
        },
    )
    assert add_prod.status_code == 201
    prod_id = add_prod.json()["product"]["id"]

    # 5 & 6. Open customer catalog & verify product visibility
    search_res = client.get("/api/catalog/products?q=Himalayan&pincode=560001")
    assert search_res.status_code == 200
    found = [p for p in search_res.json()["products"] if p["id"] == prod_id]
    assert len(found) == 1
    assert found[0]["deliverable"] is True

    # 7. Customer OTP Login (invalid OTP test + valid OTP test)
    otp_req = client.post("/api/auth/customer/send-otp", json={"phone": "9988776655"})
    assert otp_req.status_code == 200
    dev_otp = otp_req.json()["dev_otp"]

    bad_otp = client.post("/api/auth/customer/verify-otp", json={"phone": "9988776655", "otp": "000000"})
    assert bad_otp.status_code == 400

    good_otp = client.post("/api/auth/customer/verify-otp", json={"phone": "9988776655", "otp": dev_otp})
    assert good_otp.status_code == 200
    cust_token = good_otp.json()["access_token"]
    cust_headers = {"Authorization": f"Bearer {cust_token}"}

    # Unauthorized cross-role access check
    assert client.get("/api/admin/dashboard", headers=cust_headers).status_code == 403
    assert client.get("/api/seller/dashboard", headers=cust_headers).status_code == 403

    # Add customer address
    addr_res = client.post(
        "/api/customer/addresses",
        headers=cust_headers,
        json={
            "label": "Home",
            "full_name": "Vikram Mehta",
            "phone": "9988776655",
            "address_line1": "24 Residency Road",
            "locality": "MG Road",
            "city": "Bengaluru",
            "state": "Karnataka",
            "pincode": "560001",
            "is_default": True,
        },
    )
    assert addr_res.status_code == 201
    addr_id = addr_res.json()["address"]["id"]

    # 8. Add product to cart + test insufficient inventory
    over_cart = client.post(
        "/api/customer/cart/items",
        headers=cust_headers,
        json={"product_id": prod_id, "quantity": 10},
    )
    assert over_cart.status_code == 400

    add_cart = client.post(
        "/api/customer/cart/items",
        headers=cust_headers,
        json={"product_id": prod_id, "quantity": 2},
    )
    assert add_cart.status_code == 200
    assert add_cart.json()["item_count"] == 2

    # 9. Place order with online payment & test invalid signature rejection
    checkout_res = client.post(
        "/api/customer/checkout/create-order",
        headers=cust_headers,
        json={"address_id": addr_id, "payment_method": "UPI"},
    )
    assert checkout_res.status_code == 201
    order_data = checkout_res.json()
    order_id = order_data["order_id"]

    bad_sig = client.post(
        "/api/customer/checkout/verify-payment",
        headers=cust_headers,
        json={
            "order_id": order_id,
            "razorpay_order_id": order_data["razorpay_order_id"],
            "razorpay_payment_id": "pay_fake_123",
            "razorpay_signature": "tampered_signature",
        },
    )
    assert bad_sig.status_code == 400

    good_sig = client.post(
        "/api/customer/checkout/verify-payment",
        headers=cust_headers,
        json={
            "order_id": order_id,
            **order_data["dev_test_payment"],
        },
    )
    assert good_sig.status_code == 200
    assert good_sig.json()["payment_status"] == "Paid"

    # Verify inventory was deducted (5 - 2 = 3)
    prod_after = client.get(f"/api/catalog/products/{prod_id}").json()["product"]
    assert prod_after["stock_quantity"] == 3

    # 10 & 11. Check seller dashboard & update order status
    s_orders = client.get("/api/seller/orders", headers=seller_headers).json()["orders"]
    assert any(o["order_id"] == order_id for o in s_orders)

    for next_st in ["Seller Confirmed", "Preparing Order", "Packed", "Out for Delivery", "Delivered"]:
        st_res = client.patch(
            f"/api/seller/orders/{order_id}/status",
            headers=seller_headers,
            json={"status": next_st},
        )
        assert st_res.status_code == 200
        assert st_res.json()["status"] == next_st

    # 12. Verify customer sees updated status
    c_order = client.get(f"/api/customer/orders/{order_id}", headers=cust_headers).json()["order"]
    assert c_order["status"] == "Delivered"

    # 13. Admin disables product -> customer can no longer see it
    dis_res = client.patch(
        f"/api/admin/products/{prod_id}/status",
        headers=admin_headers,
        json={"is_active": False},
    )
    assert dis_res.status_code == 200
    assert client.get(f"/api/catalog/products/{prod_id}").status_code == 404
