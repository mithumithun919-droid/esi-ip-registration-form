import os
import re
import json
import time
import shutil
import secrets
from pathlib import Path
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, flash, send_from_directory, session, abort, jsonify
from werkzeug.utils import secure_filename
from PIL import Image, ImageOps

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", str(BASE_DIR / "data")))
REG_DIR = DATA_DIR / "registrations"
UPLOAD_TMP = DATA_DIR / "uploads" / "tmp"
REG_DIR.mkdir(exist_ok=True)
UPLOAD_TMP.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key")

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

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


def safe_folder_name(name: str) -> str:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', name).strip()
    name = re.sub(r'\s+', ' ', name)
    return name[:100] or "Unnamed_User"


def unique_user_folder(name: str) -> Path:
    base = safe_folder_name(name)
    candidate = REG_DIR / base
    n = 2
    while candidate.exists():
        candidate = REG_DIR / f"{base} ({n})"
        n += 1
    candidate.mkdir(parents=True, exist_ok=False)
    return candidate


def extension(filename):
    return Path(filename).suffix.lower().lstrip(".")


def compress_image(file_storage, destination: Path):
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
        import io
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
        data = buf.getvalue()
        if len(data) <= MAX_TARGET:
            best_data = data
            best_quality = quality
            if len(data) >= MIN_TARGET or quality <= 25:
                break

    if best_data is None:
        import io
        buf = io.BytesIO()
        img.thumbnail((1000, 1000), Image.Resampling.LANCZOS)
        img.save(buf, "JPEG", quality=20, optimize=True)
        best_data = buf.getvalue()
        best_quality = 20

    destination.write_bytes(best_data)
    return {
        "stored_name": destination.name,
        "size_bytes": len(best_data),
        "quality": best_quality,
        "format": "JPEG",
    }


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
        out = folder / f"{prefix}.jpg"
        info = compress_image(file_storage, out)
        info["original_name"] = original_name
        return info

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


@app.get("/")
def index():
    return render_template("form.html")


@app.post("/upload-temp")
def upload_temp():
    """Receive a document immediately after camera/gallery selection.
    This prevents mobile browsers from losing the file when the camera app returns.
    """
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

    folder = unique_user_folder(name)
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

    try:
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
            destination = folder / info["stored_name"]
            shutil.move(str(source), str(destination))
            data["documents"][field] = info
            shutil.rmtree(temp_folder, ignore_errors=True)

        (folder / "Registration_Details.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as exc:
        shutil.rmtree(folder, ignore_errors=True)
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


@app.get("/admin")
@login_required
def admin_dashboard():
    users = []
    for folder in sorted(REG_DIR.iterdir(), key=lambda p: p.name.lower()):
        if not folder.is_dir():
            continue
        details_file = folder / "Registration_Details.json"
        if details_file.exists():
            try:
                data = json.loads(details_file.read_text(encoding="utf-8"))
            except Exception:
                data = {"full_name": folder.name}
        else:
            data = {"full_name": folder.name}
        documents = [p.name for p in folder.iterdir() if p.is_file() and p.name != "Registration_Details.json"]
        users.append({
            "folder": folder.name,
            "name": data.get("full_name", folder.name),
            "submitted_at": data.get("submitted_at", ""),
            "documents": documents,
            "data": data,
        })
    return render_template("admin.html", users=users)


@app.get("/admin/user/<path:folder>/details")
@login_required
def admin_user_details(folder):
    folder_path = (REG_DIR / folder).resolve()
    if not folder_path.is_dir() or REG_DIR.resolve() not in folder_path.parents:
        abort(404)
    details_file = folder_path / "Registration_Details.json"
    if not details_file.exists():
        abort(404)
    data = json.loads(details_file.read_text(encoding="utf-8"))
    files = [p.name for p in folder_path.iterdir() if p.is_file()]
    return render_template("user_details.html", folder=folder, data=data, files=files)


@app.get("/admin/user/<path:folder>/file/<path:filename>")
@login_required
def admin_user_file(folder, filename):
    folder_path = (REG_DIR / folder).resolve()
    if not folder_path.is_dir() or REG_DIR.resolve() not in folder_path.parents:
        abort(404)
    if "/" in filename or "\\" in filename:
        abort(404)
    return send_from_directory(folder_path, filename, as_attachment=False)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
