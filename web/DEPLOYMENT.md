# Deployment, Migration & Maintenance Guide
## Charsadda Police Staff Manager v3.3 (Web Edition)

## 1. Architecture Summary
- **Backend & SSR + APIs:** Python Django 6 + Gunicorn + WhiteNoise
- **Database:** Managed PostgreSQL (`DATABASE_URL`)
- **Interactive GIS:** Leaflet.js + preserved `map_data.py`, `roads_data.py` (~27,000 Overture/OSM road segments), `routing.py`, `areas.py`, and Esri World Imagery / custom XYZ tiles
- **Reports & Urdu:** ReportLab + Noto Naskh Arabic (`arabic-reshaper`, `python-bidi`) + OpenPyXL

### Hosting Evaluation (Vercel vs Dedicated Python Host)
- **Vercel (`web/vercel.json` + `web/api/wsgi.py`):** Works for Django + Managed PostgreSQL (Neon/Supabase) because all DB persistence, backups (`backup_records` table), and routing are stateless in PostgreSQL/memory. Note Vercel's 4.5 MB payload limit and serverless cold-start/timeout limits.
- **Recommended Production Host for Police Operations:** Render / Railway / VPS (`web/render.yaml`, `web/Procfile`, `web/Dockerfile`) paired with Managed PostgreSQL (with TLS `sslmode=require` and regional data residency), optionally fronted by a custom domain or Vercel proxy.

## 2. Environment Variables (Never Commit `.env` to GitHub)
Copy `web/.env.example` and configure:
- `DJANGO_SECRET_KEY`: Long random cryptographic secret key
- `DJANGO_DEBUG`: `False`
- `DJANGO_ALLOWED_HOSTS`: Comma-separated production domains (e.g. `staff.charsaddapolice.example,your-app.onrender.com`)
- `CSRF_TRUSTED_ORIGINS`: Comma-separated HTTPS origins (e.g. `https://your-app.onrender.com`)
- `DATABASE_URL`: PostgreSQL URI (e.g. `postgresql://user:pass@host:5432/dbname?sslmode=require`)

## 3. Initial Setup & Seeding
```bash
cd web
python manage.py migrate
python manage.py seed_initial_data
python manage.py collectstatic --noinput
```

## 4. Migrating Existing Desktop `staff.db` to PostgreSQL
Your original SQLite database is opened **read-only** and never modified.
```bash
cd web
set DATABASE_URL=postgresql://USER:PASSWORD@HOST:5432/DBNAME?sslmode=require
python manage.py migrate
python manage.py migrate_sqlite_to_pg "C:\path\to\staff.db" --replace
```
The command automatically:
1. Migrates all 14 tables (`units`, `designations`, `sanctioned`, `staff`, `history`, `users`, `audit`, `settings`, `unit_areas`, `item_types`, `unit_items`, `duty_types`, `duties`, `duty_staff`, `snapshots`).
2. Preserves PBKDF2 password hashes, recovery key hashes, coordinates, and SHA-256 audit chain.
3. Resets PostgreSQL `SERIAL`/`BIGSERIAL` sequences.
4. Verifies exact row counts for every table and runs `verify_audit()` integrity check.

## 5. First Administrator Account
If migrating from a fresh empty PostgreSQL database (without `staff.db` users):
1. Open the deployed HTTPS URL in your browser.
2. The app automatically opens `/setup/` (**Create the administrator account**).
3. Enter username, full name, and strong password (≥ 8 chars, letters + digit).
4. **Save the one-time Recovery Key** (download `.txt` to a secure USB/safe) and tick the confirmation box.
5. Log in and create additional accounts under **User Accounts**.

## 6. Backups & Restoration
- **Automated Daily Backups:** Triggered automatically on daily login/dashboard access, and before every sanctioned-strength Excel import, CSV import, or restore. Stored compressed in PostgreSQL (`backup_records`), pruned to `backup_keep` (default 30).
- **Downloadable Offline Backups:** Under **Settings → Backups**, click **Download full backup (.json.gz)** to save a copy to an office drive/USB.
- **Restore:** Under **Settings → Backups** (Administrator only), restore from any stored snapshot or upload a `.json.gz`, `.json`, or legacy desktop `.db` file. A pre-restore safety snapshot is always created first.

## 7. Running Automated Tests
```bash
cd web
python manage.py test core --verbosity=2
```
