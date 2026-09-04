import os
import re
import json
import time
import shutil
import secrets
import io
from pathlib import Path
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, flash, session, abort, jsonify, send_file
from werkzeug.utils import secure_filename
from PIL import Image, ImageOps
from supabase import create_client

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_TMP = BASE_DIR / "uploads" / "tmp"
UPLOAD_TMP.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key")

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip()
SUPABASE_SERVICE_ROLE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
SUPABASE_BUCKET = os.environ.get("SUPABASE_BUCKET", "esi-ip-documents").strip()

supabase = None
if SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY:
    supabase = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
MIN_TARGET = 50 * 1024
MAX_TARGET = 100 * 1024
ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
ALLOWED_EXTENSIONS = ALLOWED_IMAGE_EXTENSIONS | {"pdf"}

DOCUMENT_FIELDS = {
    "employee_identity": "ESI_IP_Identity_Document",
    "family_member_1_doc": "Family_Member_1_Document",
    "family_member_2_doc": "Family_Member_2_Document",
    "family_member_3_doc": "Family_Member_3_Document",
    "family_member_4_doc": "Family_Member_4_Document",
}


def require_storage():
    if supabase is None:
        raise RuntimeError("Supabase is not configured. Add SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY in Render Environment Variables.")


def safe_folder_name(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', name).strip()
    name = re.sub(r'\s+', ' ', name)
    return name[:100] or "Unnamed_User"


def extension(filename):
    return Path(filename).suffix.lower().lstrip(".")


def compress_image(file_storage):
    """Compress an uploaded image to approximately 50-100 KB when possible."""
    file_storage.stream.seek(0)
    img = Image.open(file_storage.stream)
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "L"):
        bg = Image.new("RGB", img.size, "white")
        if "A" in img.getbands():
            bg.paste(img, mask=img.getchannel("A"))
        else:
            bg.paste(img)
        img = bg
    else:
        img = img.convert("RGB")

    max_dimension = 1800
    scale = min(1.0, max_dimension / max(img.size))
    if scale < 1:
        img = img.resize((int(img.width * scale), int(img.height * scale)), Image.Resampling.LANCZOS)

    best_data = None
    best_quality = None
    for quality in range(85, 14, -5):
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
        data = buf.getvalue()
        if len(data) <= MAX_TARGET:
            best_data = data
            best_quality = quality
            if len(data) >= MIN_TARGET or quality <= 25:
                break

    if best_data is None:
        buf = io.BytesIO()
        img.thumbnail((1000, 1000), Image.Resampling.LANCZOS)
        img.save(buf, "JPEG", quality=20, optimize=True)
        best_data = buf.getvalue()
        best_quality = 20

    return best_data, best_quality


def save_upload(file_storage, folder: Path, prefix: str):
    if not file_storage or not file_storage.filename:
        return None

    file_storage.stream.seek(0, os.SEEK_END)
    size = file_storage.stream.tell()
    file_storage.stream.seek(0)

    if size > MAX_UPLOAD_BYTES:
        raise ValueError(f"{prefix}: file is larger than 10 MB.")

    ext = extension(file_storage.filename)
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(f"{prefix}: only JPG, JPEG, PNG, WEBP and PDF files are allowed.")

    original_name = secure_filename(file_storage.filename) or "document"

    if ext in ALLOWED_IMAGE_EXTENSIONS:
        data, quality = compress_image(file_storage)
        out = folder / f"{prefix}.jpg"
        out.write_bytes(data)
        return {
            "stored_name": out.name,
            "size_bytes": len(data),
            "quality": quality,
            "original_name": original_name,
            "format": "JPEG",
        }

    out = folder / f"{prefix}.pdf"
    file_storage.save(out)
    final_size = out.stat().st_size
    return {
        "stored_name": out.name,
        "size_bytes": final_size,
        "original_name": original_name,
        "format": "PDF",
        "warning": "PDF retained as PDF; automatic 50-100 KB image compression is applied to image uploads.",
    }


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not session.get("admin_logged_in"):
            return redirect(url_for("admin_login"))
        return fn(*args, **kwargs)
    return wrapper


def valid_temp_token(token):
    return bool(token) and re.fullmatch(r"[A-Za-z0-9_-]{20,100}", token) is not None


def storage_list(path=""):
    require_storage()
    return supabase.storage.from_(SUPABASE_BUCKET).list(path, {"limit": 1000, "offset": 0, "sortBy": {"column": "name", "order": "asc"}})


def storage_upload(path, local_path, content_type):
    require_storage()
    with open(local_path, "rb") as f:
        data = f.read()
    return supabase.storage.from_(SUPABASE_BUCKET).upload(
        path,
        data,
        {"content-type": content_type, "upsert": "false"},
    )


def storage_download(path):
    require_storage()
    return supabase.storage.from_(SUPABASE_BUCKET).download(path)


def content_type_for(filename):
    ext = extension(filename)
    if ext == "pdf":
        return "application/pdf"
    return "image/jpeg"


def choose_unique_folder(name):
    """Choose Name, Name (2), Name (3), ... using the private Storage bucket."""
    base = safe_folder_name(name)
    existing = {item.get("name") for item in storage_list("registrations") if item.get("name")}
    if base not in existing:
        return base
    n = 2
    while f"{base} ({n})" in existing:
        n += 1
    return f"{base} ({n})"


@app.get("/")
def index():
    return render_template("form.html")


@app.post("/upload-temp")
def upload_temp():
    """Receive a document immediately after camera/gallery selection."""
    field = request.form.get("field", "")
    file_obj = request.files.get("file")
    if field not in DOCUMENT_FIELDS or not file_obj or not file_obj.filename:
        return jsonify({"ok": False, "error": "Please select a valid document."}), 400

    token = secrets.token_urlsafe(24)
    temp_folder = UPLOAD_TMP / token
    temp_folder.mkdir(parents=True, exist_ok=False)
    try:
        prefix = DOCUMENT_FIELDS[field]
        info = save_upload(file_obj, temp_folder, prefix)
        (temp_folder / "meta.json").write_text(
            json.dumps({"field": field, "info": info}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return jsonify({"ok": True, "token": token, "name": info["original_name"], "format": info["format"]})
    except Exception as exc:
        shutil.rmtree(temp_folder, ignore_errors=True)
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.post("/submit")
def submit():
    name = request.form.get("full_name", "").strip()
    required_text = {
        "date_of_birth": "Date of Birth is required.",
        "gender": "Gender is required.",
        "father_spouse_name": "Father or Spouse Name is required.",
        "current_address": "Current Residential Address is required.",
        "nominee_relationship": "Nominee Relationship is required.",
    }
    if not name:
        flash("Full Name is required.", "error")
        return redirect(url_for("index"))
    for field, message in required_text.items():
        if not request.form.get(field, "").strip():
            flash(message, "error")
            return redirect(url_for("index"))

    for field in DOCUMENT_FIELDS:
        if not valid_temp_token(request.form.get(field + "_token", "")):
            flash("Please upload all required documents before submitting.", "error")
            return redirect(url_for("index"))

    data = {
        "full_name": name,
        "date_of_birth": request.form.get("date_of_birth", "").strip(),
        "gender": request.form.get("gender", "").strip(),
        "father_spouse_name": request.form.get("father_spouse_name", "").strip(),
        "family_member_1": request.form.get("family_member_1", "").strip(),
        "family_member_2": request.form.get("family_member_2", "").strip(),
        "family_member_3": request.form.get("family_member_3", "").strip(),
        "family_member_4": request.form.get("family_member_4", "").strip(),
        "current_address": request.form.get("current_address", "").strip(),
        "nominee_relationship": request.form.get("nominee_relationship", "").strip(),
        "uan_number": request.form.get("uan_number", "").strip(),
        "date_of_joining": request.form.get("date_of_joining", "").strip(),
        "submitted_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "documents": {},
    }

    folder_name = None
    uploaded_paths = []
    try:
        require_storage()
        folder_name = choose_unique_folder(name)
        base_prefix = f"registrations/{folder_name}"

        for field, prefix in DOCUMENT_FIELDS.items():
            token = request.form.get(field + "_token", "")
            temp_folder = (UPLOAD_TMP / token).resolve()
            if UPLOAD_TMP.resolve() not in temp_folder.parents or not temp_folder.is_dir():
                raise ValueError("One of the uploaded documents could not be found. Please upload it again.")

            meta_file = temp_folder / "meta.json"
            if not meta_file.exists():
                raise ValueError("One of the uploaded documents is invalid. Please upload it again.")
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            if meta.get("field") != field:
                raise ValueError("Invalid document selection.")

            info = meta["info"]
            source = temp_folder / info["stored_name"]
            if not source.is_file():
                raise ValueError("One of the uploaded documents is missing. Please upload it again.")

            remote_path = f"{base_prefix}/{info['stored_name']}"
            storage_upload(remote_path, source, content_type_for(info["stored_name"]))
            uploaded_paths.append(remote_path)
            data["documents"][field] = info
            shutil.rmtree(temp_folder, ignore_errors=True)

        details_path = f"{base_prefix}/Registration_Details.json"
        details_bytes = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
        supabase.storage.from_(SUPABASE_BUCKET).upload(
            details_path,
            details_bytes,
            {"content-type": "application/json", "upsert": "false"},
        )
    except Exception as exc:
        # Best-effort cleanup of objects created for this registration.
        for remote_path in uploaded_paths:
            try:
                supabase.storage.from_(SUPABASE_BUCKET).remove([remote_path])
            except Exception:
                pass
        flash(str(exc), "error")
        return redirect(url_for("index"))

    return render_template("success.html", name=name)


@app.get("/admin/login")
def admin_login():
    return render_template("admin_login.html")


@app.post("/admin/login")
def admin_login_post():
    username = request.form.get("username", "")
    password = request.form.get("password", "")
    if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
        session["admin_logged_in"] = True
        return redirect(url_for("admin_dashboard"))
    flash("Invalid username or password.", "error")
    return redirect(url_for("admin_login"))


@app.get("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("admin_login"))


def read_details(folder_name):
    raw = storage_download(f"registrations/{folder_name}/Registration_Details.json")
    return json.loads(raw.decode("utf-8"))


def list_user_folders():
    items = storage_list("registrations")
    return sorted([item["name"] for item in items if item.get("name") and item.get("id") is None], key=str.lower)


def list_user_files(folder_name):
    items = storage_list(f"registrations/{folder_name}")
    return sorted([item["name"] for item in items if item.get("name")], key=str.lower)


@app.get("/admin")
@login_required
def admin_dashboard():
    users = []
    try:
        for folder_name in list_user_folders():
            try:
                data = read_details(folder_name)
            except Exception:
                data = {"full_name": folder_name, "submitted_at": ""}
            documents = [n for n in list_user_files(folder_name) if n != "Registration_Details.json"]
            users.append({
                "folder": folder_name,
                "name": data.get("full_name", folder_name),
                "submitted_at": data.get("submitted_at", ""),
                "documents": documents,
                "data": data,
            })
    except Exception as exc:
        flash(f"Could not load registrations: {exc}", "error")
    return render_template("admin.html", users=users)


@app.get("/admin/user/<path:folder>/details")
@login_required
def admin_user_details(folder):
    if not folder or folder.startswith("/") or ".." in Path(folder).parts:
        abort(404)
    try:
        data = read_details(folder)
        files = list_user_files(folder)
    except Exception:
        abort(404)
    return render_template("user_details.html", folder=folder, data=data, files=files)


@app.get("/admin/user/<path:folder>/file/<path:filename>")
@login_required
def admin_user_file(folder, filename):
    if not folder or folder.startswith("/") or ".." in Path(folder).parts:
        abort(404)
    if not filename or "/" in filename or "\\" in filename or filename in {".", ".."}:
        abort(404)
    try:
        data = storage_download(f"registrations/{folder}/{filename}")
    except Exception:
        abort(404)
    mimetype = "application/pdf" if extension(filename) == "pdf" else "image/jpeg" if extension(filename) in ALLOWED_IMAGE_EXTENSIONS else "application/octet-stream"
    return send_file(io.BytesIO(data), mimetype=mimetype, download_name=filename, as_attachment=False)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
