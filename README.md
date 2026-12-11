# किराया प्रबंधन — Tenant & Rent Management System

[![Python](https://img.shields.io/badge/python-3.13%2B-blue)]()
[![Django](https://img.shields.io/badge/django-6.1-green)]()
[![Database](https://img.shields.io/badge/PostgreSQL%20%7C%20SQLite-Neon%20Ready-informational)]()
[![PWA](https://img.shields.io/badge/PWA-Installable-success)]()

A full-featured **Tenant & Rent Management** web application built with **Django 6.1**, designed for landlords and property owners to manage properties/rooms, tenants, monthly rent & electricity billing, partial/full payments, UPI QR codes, expenses, tenant documents, and a self-service tenant portal — ready for local use or cloud deployment on **Render + Neon PostgreSQL**.

---

## Table of Contents

- [Features](#features)
- [User Roles & Permissions](#user-roles--permissions)
- [Tech Stack](#tech-stack)
- [Screenshots](#screenshots)
- [Local Quickstart (Linux / macOS / Windows)](#local-quickstart-linux--macos--windows)
- [Installation on Termux (Android)](#installation-on-termux-android)
- [Environment Variables](#environment-variables)
- [Deploying to Render + Neon (PostgreSQL)](#deploying-to-render--neon-postgresql)
- [Android App (APK & Play Store AAB)](#android-app-apk--play-store-aab)
- [Migrating Local SQLite Data to Neon](#migrating-local-sqlite-data-to-neon)
- [Testing](#testing)
- [Project Structure](#project-structure)
- [Maintainer](#maintainer)

---

## Features

- **Property & Room Management**: Add and edit properties/rooms with addresses, monthly rent defaults, and active tenant counts (`/properties/`).
- **Tenant Lifecycle Management**:
  - Add/edit active tenants, assign rooms, track security deposits, and configure per-tenant billing days (`1–28`).
  - Move-out workflow with security refund tracking and move-out notes, plus a Previous/Inactive Tenants archive (`/inactive-tenants/`) with one-click reactivation.
- **Billing & Payments**:
  - Single-tenant and **Bulk Monthly Bill Generation** (`/bulk-bills/`) with rent + electricity units/charges and duplicate-month protection.
  - Partial and full payment recording (`Cash` / `Digital`), individual payment editing/deletion, and automatic bill status syncing (`PENDING`, `PARTIAL`, `PAID`).
  - **Printable Rent Receipts** (`/receipt/<id>/`) with print-friendly CSS.
  - **Dynamic UPI QR Code** (`/upi-qr/<id>/`) for remaining balances using `UPI_ID` and `UPI_NAME`.
  - **Smart WhatsApp Reminders** (`/send-whatsapp/<id>/`) powered by Gemini AI (with automatic fallback template when `GEMINI_API_KEY` is not set).
- **Tenant Self-Service Portal**: Create, toggle, or reset tenant login credentials (`/tenant-login/<id>/`) so tenants can sign in and view their bills, receipts, UPI QR codes, and uploaded documents at `/my-rent/`.
- **Documents Vault**: Upload, view (inline PDF/image or download), and delete tenant documents (`Aadhaar Card`, `Rent Agreement`, `Photo`, `Police Verification`, `Other`) with 5 MB file validation.
- **Expense Tracking & Financial Summary**: Track categorized expenses (`Maintenance`, `Water`, `Electricity`, `Cleaning`, `Repairs`, `Tax`, `Other`) with month/category/property filters, total collected, pending dues, expenses, and net profit cards.
- **CSV Exports & Google Sheets Sync**:
  - Export bills (`/export/bills/`) and filtered expenses (`/export/expenses/`) as UTF-8 CSVs.
  - Optional asynchronous audit logging to Google Sheets via `GOOGLE_SHEET_ID` and `GOOGLE_SHEETS_CREDENTIALS_JSON` (or local `credentials.json`).
- **Progressive Web App (PWA)**: Installable on mobile & desktop (`/manifest.webmanifest`, `/sw.js`, `/offline/`).

---

## User Roles & Permissions

| Role | Account Setup | Access Level |
| :--- | :--- | :--- |
| **Owner / Admin** | `is_superuser=True` or `is_staff=True` (not in `View Only` group) | Full access to dashboard, billing, payments, expenses, tenant logins, document uploads/deletes, and `/admin/`. |
| **View Only (Staff)** | `is_staff=False`, `is_superuser=False`, member of **`View Only`** group | Read-only access to Dashboard, Properties, Tenant Bills, Receipts, UPI QR, Expenses, Previous Tenants, Documents (View only), and CSV exports. All Add/Edit/Delete/Upload/Payment/WhatsApp actions and `/admin/` are blocked (`403` / login redirect). |
| **Tenant** | Linked via `Tenant.user` (`is_staff=False`, `is_superuser=False`) | Restricted to `/my-rent/` plus their own receipts, UPI QR codes, and documents. |

To add another **View Only** user from `/admin/`:
1. Create a user under **Authentication and Authorization → Users** (keep **Staff status** and **Superuser status** unchecked).
2. Add the user to the **`View Only`** group (created automatically by migration `0013_create_view_only_group`).

---

## Tech Stack

- **Backend**: Python 3.13+, Django 6.1, Django REST Framework, SimpleJWT, Gunicorn
- **Database**: PostgreSQL (Neon recommended for production via `dj-database-url` & `psycopg`) / SQLite (local default when `DATABASE_URL` is unset)
- **Static Files**: WhiteNoise (`CompressedStaticFilesStorage`)
- **Frontend**: Bootstrap 5, Django Templates, PWA Service Worker, Flutter Mobile App (`flutter_app/`)
- **Integrations**: `qrcode` + `pillow`, `gspread` + `google-auth`, Gemini API (`requests`)

---

## Screenshots

| Dashboard | Add Expense |
| :---: | :---: |
| ![Dashboard](docs/screenshots/dashboard.png) | ![Add Expense](docs/screenshots/add-expense.png) |

| Expense List | Record Payment |
| :---: | :---: |
| ![Expense List](docs/screenshots/expense-list.png) | ![Record Payment](docs/screenshots/record-payment.png) |

| Bill History |
| :---: |
| ![Bill History](docs/screenshots/bill-history.png) |

---

## Local Quickstart (Linux / macOS / Windows)

1. **Clone the repository**
   ```bash
   git clone https://github.com/kbulbul026-coder/my-django-app.git
   cd my-django-app
   ```

2. **Create and activate a virtual environment**
   ```bash
   python -m venv venv
   source venv/bin/activate   # On Windows: venv\Scripts\activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure environment variables**
   ```bash
   cp .env.example .env
   ```
   For local development, set `DEBUG=True` in `.env` and leave `DATABASE_URL=` blank to use local `db.sqlite3`.

5. **Run migrations and create an admin user**
   ```bash
   python manage.py migrate
   python manage.py createsuperuser
   ```

6. **Start the development server**
   ```bash
   python manage.py runserver
   ```
   Open `http://127.0.0.1:8000` in your browser.

---

## Installation on Termux (Android)

1. **Update Termux and install system packages**
   ```bash
   pkg update && pkg upgrade -y
   pkg install python git libpq -y
   ```
   *(Installing `libpq` allows `psycopg` to connect to Neon PostgreSQL directly from Termux.)*

2. **Set up virtualenv and dependencies**
   ```bash
   python -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```
   *(If `psycopg[binary]` does not have an Android wheel for your Python version, install pure-Python `psycopg>=3.2.0` which uses Termux's `libpq`.)*

3. **Migrate & run**
   ```bash
   cp .env.example .env
   # Set DEBUG=True in .env for local sqlite usage
   python manage.py migrate
   python manage.py createsuperuser
   python manage.py runserver 0.0.0.0:8000
   ```

---

## Environment Variables

`config/settings.py` automatically loads `.env` in local development without overriding platform environment variables. See [`.env.example`](.env.example):

| Variable | Description |
| :--- | :--- |
| `SECRET_KEY` | Django secret key (**required** when `DEBUG=False`; auto-generated in `render.yaml`). |
| `DEBUG` | `True` for local dev, `False` for production. |
| `ALLOWED_HOSTS` | Comma-separated hostnames (Render's `RENDER_EXTERNAL_HOSTNAME` is added automatically). |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated trusted origins (`https://<RENDER_EXTERNAL_HOSTNAME>` is added automatically). |
| `DATABASE_URL` | PostgreSQL connection URL (e.g., Neon). Leave empty locally to use `db.sqlite3`. |
| `UPI_ID` | Owner UPI ID for dynamic QR generation. |
| `UPI_NAME` | Payee display name on UPI QR and receipts. |
| `GEMINI_API_KEY` | *(Optional)* Google AI Studio key for AI-generated WhatsApp payment reminders. |
| `GOOGLE_SHEET_ID` | *(Optional)* Google Sheet ID for audit logging. |
| `GOOGLE_SHEETS_CREDENTIALS_JSON` | *(Optional)* Single-line JSON string of the Google service account credentials (used on Render). |
| `GOOGLE_SHEETS_CREDENTIALS` | *(Optional)* Local path to `credentials.json` (default `credentials.json`). |
| `DJANGO_SUPERUSER_USERNAME` / `EMAIL` / `PASSWORD` | *(Optional)* Auto-creates an initial superuser during `build.sh` on first deploy. Remove `DJANGO_SUPERUSER_PASSWORD` after first login. |
| `ANDROID_PACKAGE_NAME` | *(Optional)* Android TWA application ID served in `/.well-known/assetlinks.json` (default `com.kbulbul.kirayaapp`). |
| `ANDROID_ASSETLINKS_SHA256` | *(Optional)* Comma-separated SHA-256 signing certificate fingerprints for Play Store TWA domain verification. |
| `CORS_ALLOWED_ORIGINS` | *(Optional)* Comma-separated origins allowed for API requests (e.g., Flutter Web). |

---

## Deploying to Render + Neon (PostgreSQL)

This repo includes [`render.yaml`](render.yaml) (Render Blueprint) and [`build.sh`](build.sh) for one-click deployment:

1. **Create a Neon Database**:
   - Create a project at [neon.tech](https://neon.tech) and copy the direct `postgresql://...?sslmode=require` connection string.
2. **Deploy via Render Blueprint**:
   - On [render.com](https://render.com), go to **New + → Blueprint** and connect `kbulbul026-coder/my-django-app`.
   - Render runs `./build.sh` (`pip install`, `collectstatic`, `migrate`, optional superuser creation) and starts `gunicorn config.wsgi:application`.
   - Fill in `DATABASE_URL`, `UPI_ID`, `UPI_NAME`, and optional integration keys (`GEMINI_API_KEY`, `GOOGLE_SHEET_ID`, `GOOGLE_SHEETS_CREDENTIALS_JSON`).

> **Note on Media Uploads**: Render's free instance disk is ephemeral, so uploaded `TenantDocument` files do not persist across service restarts unless external object storage (e.g., S3/Cloudinary/R2) is configured.

---

## Android App (APK & Play Store AAB)

The repository includes an official **Trusted Web Activity (TWA)** Android wrapper project in [`android_twa/`](android_twa/) (`applicationId: com.kbulbul.kirayaapp`) and an automated GitHub Actions build workflow in [`.github/workflows/android-build.yml`](.github/workflows/android-build.yml).

### 1. Download Direct APK (GitHub Releases or Actions)
- **GitHub Releases (Fastest)**: Download the latest APK directly from [**Releases**](https://github.com/kbulbul026-coder/my-django-app/releases) (`kiraya-management-v*.apk`).
- **Automated Updates on New Versions**: Whenever a version tag (e.g., `git tag v1.0.1 && git push origin v1.0.1`) is pushed or **Run workflow** is triggered with a `release_tag`, GitHub Actions automatically builds and attaches the updated `.apk` and `.aab` to GitHub Releases.
- **GitHub Actions Artifacts**: Every build under **Actions → Build Android APK & AAB (Play Store TWA)** also provides `kiraya-app-debug-apk`, `kiraya-app-release-apk`, and `kiraya-app-playstore-aab`.

### 2. Preparing a Signed `.aab` for Google Play Store
Before uploading `.aab` to Google Play Console, configure a permanent release upload keystore in **GitHub Repository → Settings → Secrets and variables → Actions**:

1. Generate an upload keystore once (keep the `.jks` file and passwords safely backed up):
   ```bash
   keytool -genkey -v -keystore release-keystore.jks -keyalg RSA -keysize 2048 -validity 10000 -alias kiraya
   base64 -w 0 release-keystore.jks
   ```
2. Add these 4 GitHub Actions Secrets:
   - `ANDROID_KEYSTORE_BASE64`: single-line base64 output of `release-keystore.jks`
   - `ANDROID_KEYSTORE_PASSWORD`: keystore password
   - `ANDROID_KEY_ALIAS`: key alias (e.g., `kiraya`)
   - `ANDROID_KEY_PASSWORD`: key password
3. Re-run **Build Android APK & AAB (Play Store TWA)** in GitHub Actions to generate a Play-Store-signed `app-release.aab`.
4. **Play Console & Fullscreen TWA Verification**:
   - Use **`https://tenant-management-4bt5.onrender.com/privacy-policy/`** as the Privacy Policy URL in Play Console.
   - Copy the **SHA-256 certificate fingerprint** from Play Console (**App integrity → App signing**) and set it as `ANDROID_ASSETLINKS_SHA256` in Render Environment Variables.
   - Verify `https://tenant-management-4bt5.onrender.com/.well-known/assetlinks.json` returns your package name and fingerprint so the installed Play Store app opens fullscreen without a browser URL bar.

---

## Migrating Local SQLite Data to Neon

To copy existing local data into a fresh Neon database:

```bash
python manage.py dumpdata rental auth.user --natural-foreign --indent 2 -o backup.json
DATABASE_URL="postgresql://..." python manage.py migrate
DATABASE_URL="postgresql://..." python manage.py loaddata backup.json
rm -f backup.json
```

---

## Testing

Run the test suite (covers auth/security, billing & payments, move-out/reactivate, tenant portal, View Only role, PWA endpoints, and Google Sheets config):

```bash
python manage.py test
```

---

## Project Structure

```text
├── build.sh                  # Render build script (install, collectstatic, migrate)
├── render.yaml               # Render Blueprint service & env var definition
├── requirements.txt          # Python dependencies
├── .env.example              # Environment variable template
├── .github/workflows/        # GitHub Actions TWA & Flutter APK build workflows
├── android_twa/              # Android Trusted Web Activity (TWA) Gradle project
├── flutter_app/              # Native Flutter app (Owner, View Only & Tenant Portal)
├── config/
│   ├── settings.py           # Env-driven Django settings (SQLite/Neon, WhiteNoise, DRF/JWT, security)
│   └── urls.py               # Root URL routing, auth & /api/ endpoints
└── rental/
    ├── api/                  # DRF + SimpleJWT REST API (permissions, serializers, views, urls)
    ├── services.py           # Shared domain logic for web views and REST API
    ├── models.py             # Property, Tenant, RentRecord, Payment, Expense, TenantDocument
    ├── roles.py              # Owner vs View Only role helpers
    ├── context_processors.py # Exposes is_owner, is_viewer, can_view_rental to templates
    ├── views.py              # Views, CSV exports, UPI QR, PWA, assetlinks & privacy policy
    ├── ai_helpers.py         # Gemini WhatsApp reminder helper
    ├── sheets_helper.py      # Async Google Sheets logger
    ├── urls.py               # App URL routes
    ├── migrations/           # Schema & View Only group migrations (0001–0013)
    ├── static/rental/icons/  # PWA icons (192x192, 512x512)
    └── templates/            # Bootstrap 5 templates, privacy policy & PWA offline/sw
```

---

## Maintainer

**K. Bulbul** (`kbulbul026-coder`) — open issues or pull requests on GitHub.
