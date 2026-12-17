# ZestBasket — Full-Stack Indian Online Grocery Platform

**ZestBasket** is a full-stack multi-seller Indian online grocery and daily essentials platform inspired by modern quick-commerce apps, featuring three interconnected web applications powered by a shared FastAPI backend, SQLAlchemy database, and real-time Server-Sent Events (SSE) synchronization.

## Applications & Portals

| Portal | URL | Purpose |
| :--- | :--- | :--- |
| **Customer Shopping Website** | `/` | Browse 11+ categories, PIN code delivery check, search, product details, cart sync, `+91` OTP login, checkout & order tracking |
| **Seller Management Dashboard** | `/seller` | Seller registration & approval status, product CRUD & image uploads, inventory/price updates, order fulfillment, service PIN codes |
| **Super Admin Control Panel** | `/admin` | Platform analytics, seller approvals/suspensions, category & product moderation, order monitoring, banners, coupons & delivery settings |

---

## Tech Stack

- **Backend**: Python 3.14, FastAPI, Uvicorn, Pydantic v2, PyJWT, HTTPX
- **Database**: SQLAlchemy 2.x (SQLite `zestbasket.db` out-of-the-box for local dev; **PostgreSQL** via `DATABASE_URL` in production)
- **Frontend**: React 18 + Tailwind CSS + SSE real-time event sync (`frontend/customer.html`, `frontend/seller.html`, `frontend/admin.html`)
- **Authentication**:
  - **Customer**: Indian `+91` Mobile OTP (Firebase Phone Auth ID token verification in production; clearly labeled Development-Only Testing OTP mode when `FIREBASE_WEB_API_KEY` is unset)
  - **Seller & Admin**: Email/password (`scrypt` salted hashes) + Role-based JWT
- **Payments**: Razorpay Orders API + server-side HMAC-SHA256 signature verification (`UPI`, `Debit Card`, `Credit Card`, `Net Banking`, `Cash on Delivery`; Dev Razorpay Test mode when keys are unset)

---

## Quick Start (Local Development)

1. **Create & activate virtual environment** (already set up in `.venv` if running in this workspace):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

2. **Configure environment variables**:
   Copy `.env.example` to `.env` and customize as needed:
   ```powershell
   Copy-Item .env.example .env
   ```

3. **Run the platform**:
   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
   ```
   Open in your browser:
   - Customer Store: `http://localhost:8000/`
   - Seller Hub: `http://localhost:8000/seller`
   - Super Admin: `http://localhost:8000/admin`
   - Interactive API Docs (Swagger): `http://localhost:8000/docs`

### Sample Development Credentials (Seeded Automatically)
- **Super Admin**: `admin@zestbasket.in` / `Admin@ZestBasket2026`
- **Sample Seller 1**: `seller1@zestbasket.in` / `Seller@1234`
- **Sample Seller 2**: `seller2@zestbasket.in` / `Seller@1234`
- **Customer OTP Login**: Enter any valid 10-digit Indian mobile number (starts with `6–9`); in dev mode the 6-digit test OTP is shown in the dev banner.
- **Serviceable Sample PIN Codes**: `560001`, `560034`, `560038`, `400001`, `400050`, `411001`, `110001`
- **Sample Coupons**: `WELCOME50`, `FRESH10`

---

## Running End-to-End Tests

Run the full automated lifecycle test suite (seller registration -> admin approval -> product creation -> customer OTP login -> cart -> payment signature verification -> atomic stock deduction -> seller fulfillment -> customer tracking -> admin moderation):

```powershell
.\.venv\Scripts\python.exe -m pytest -v tests/test_e2e.py
```

---

## Deploying to Vercel

This repository is pre-configured for **Vercel** (`vercel.json`, `api/index.py`, `.vercelignore`, and `/tmp` read-only filesystem handling).

1. **Push your code** to GitHub/GitLab/Bitbucket and import the project in **Vercel**.
2. **Add Environment Variables** in Vercel Project Settings:
   - `APP_ENV=production`
   - `DATABASE_URL=postgresql://USER:PASS@HOST/DB?sslmode=require` (use Neon, Supabase, or Vercel Postgres — SQLite on `/tmp` is ephemeral on serverless)
   - `JWT_SECRET_KEY=<64-char random hex>`
   - `FIREBASE_WEB_API_KEY=<your key>`
   - `FIREBASE_PROJECT_ID=<your project id>`
   - `RAZORPAY_KEY_ID` & `RAZORPAY_KEY_SECRET` (optional for online payments)
3. **Authorize your Vercel domain** (`your-app.vercel.app`) in **Firebase Console → Authentication → Settings → Authorized domains** so phone OTP login works on your live domain.
4. Click **Deploy** — Vercel will automatically install `requirements.txt` and route all traffic through `api/index.py`.

---

## Production Deployment Guide (VPS / Docker / Cloud Run)

1. **Set `APP_ENV=production`** in `.env` (disables all development-only OTP/payment shortcuts).
2. **PostgreSQL**: Set `DATABASE_URL=postgresql+psycopg2://USER:PASS@HOST:5432/zestbasket`.
3. **Strong JWT Secret**: Generate a 64-char hex secret for `JWT_SECRET_KEY`.
4. **Firebase Phone Auth**: Set `FIREBASE_WEB_API_KEY` and `FIREBASE_PROJECT_ID` from your Firebase Console.
5. **Razorpay**: Set `RAZORPAY_KEY_ID` and `RAZORPAY_KEY_SECRET` from your Razorpay Dashboard.
6. **Run behind HTTPS reverse proxy** (Nginx / Caddy / Cloud Run / Render / Railway):
   ```bash
   uvicorn backend.main:app --host 0.0.0.0 --port 8000 --workers 4
   ```
7. **Media Storage**: Mount persistent storage for `uploads/` or front it with S3/Cloudflare R2 + CDN.
