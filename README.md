# ESI IP New Registration Form

Google Forms-style bilingual English + Kannada ESI IP registration form built with Flask.

## Storage

The app uses a **private Supabase Storage bucket** for persistent registrations and uploaded documents.

Required Render environment variables:

- `SUPABASE_URL` = your Supabase Project URL
- `SUPABASE_SERVICE_ROLE_KEY` = the value of the server secret key named `esi_ip_registration_server`
- `SUPABASE_BUCKET` = `esi-ip-documents`
- `SECRET_KEY` = a long random Flask session secret
- `ADMIN_USERNAME` = your admin username
- `ADMIN_PASSWORD` = your strong admin password

Never expose `SUPABASE_SERVICE_ROLE_KEY` in browser code, GitHub, or public screenshots.

## Storage layout

Each registration gets exactly one folder under `registrations/`, based on Full Name. Duplicate names become `Name`, `Name (2)`, etc.

Example:

`registrations/Mithun Kumar/Registration_Details.json`

and the five uploaded documents are stored in that same folder.

## Upload behavior

- JPG/JPEG/PNG/WEBP images are compressed to approximately 50-100 KB where possible.
- PDFs remain PDFs.
- Maximum original upload size is 10 MB.
- Mobile camera/gallery selection is uploaded immediately to a temporary server location so returning from the camera app does not lose the selected file.

## Run locally

```bash
pip install -r requirements.txt
set SUPABASE_URL=...
set SUPABASE_SERVICE_ROLE_KEY=...
set SUPABASE_BUCKET=esi-ip-documents
python app.py
```

For production on Render:

```bash
gunicorn app:app
```
