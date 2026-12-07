import os
import sys
from io import BytesIO
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from werkzeug.utils import secure_filename

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from flask import Flask, jsonify, request, send_from_directory, send_file, g
from flask_cors import CORS
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.exceptions import RequestEntityTooLarge
from PIL import Image, UnidentifiedImageError

from backend.config import Config
from backend.firebase_service import FirebaseService
from backend.storage import FirestoreStore, MemoryStore
from backend.auth_middleware import require_auth, require_roles
from backend.authority_scope import (
    complaint_in_authority_jurisdiction,
    parse_jurisdiction_cities,
)
from machine_learning.urgency_model import UrgencyModel
from machine_learning.category_model import CategoryModel
from machine_learning.duplicate_detection import DuplicateDetector


def create_app(test_config=None):
    app = Flask(__name__, static_folder=str(ROOT / "frontend"), static_url_path="")
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    app.config["ROOT"] = ROOT
    app.config["UPLOAD_FOLDER"].mkdir(parents=True, exist_ok=True)
    private_folder = Path(app.config.get("PRIVATE_UPLOAD_FOLDER", ROOT / "private_uploads"))
    private_folder.mkdir(parents=True, exist_ok=True)
    app.config["PRIVATE_UPLOAD_FOLDER"] = private_folder

    CORS(app, origins=app.config["ALLOWED_ORIGINS"])
    Limiter(
        get_remote_address,
        app=app,
        storage_uri=app.config["RATELIMIT_STORAGE_URI"],
        default_limits=["240 per minute"],
    )

    firebase = FirebaseService(
        app.config["FIREBASE_PROJECT_ID"],
        app.config["FIREBASE_CREDENTIALS_JSON"],
        app.config["FIREBASE_STORAGE_BUCKET"],
    )
    if not app.config["DEMO_MODE"] and not app.testing:
        missing_configuration = []
        if not firebase.db:
            missing_configuration.append("Firebase Admin credentials and Firestore")
        if not firebase.bucket:
            missing_configuration.append("FIREBASE_STORAGE_BUCKET")
        for key in (
            "FIREBASE_WEB_API_KEY",
            "FIREBASE_AUTH_DOMAIN",
            "FIREBASE_PROJECT_ID",
            "FIREBASE_APP_ID",
        ):
            if not app.config.get(key):
                missing_configuration.append(key)
        secret = str(app.config["SECRET_KEY"])
        if secret in {"development-only-change-me", "change-this-local-secret"} or len(secret) < 32:
            missing_configuration.append("FLASK_SECRET (at least 32 characters)")
        if app.config["RATELIMIT_STORAGE_URI"].startswith("memory://"):
            missing_configuration.append("shared RATELIMIT_STORAGE_URI")
        if missing_configuration:
            raise RuntimeError(
                "Production startup blocked; configure: "
                + ", ".join(missing_configuration)
            )
    store = FirestoreStore(firebase.db) if firebase.db else MemoryStore()
    urgency = UrgencyModel()
    category = CategoryModel()
    duplicate = DuplicateDetector(store)

    app.extensions["firebase"] = firebase
    app.extensions["store"] = store

    @app.errorhandler(RequestEntityTooLarge)
    def request_too_large(_error):
        return jsonify({"error": "Upload is too large; maximum request size is 10 MB"}), 413

    def authenticated_if_configured(view):
        return require_auth(firebase)(view) if firebase.db or not app.config["DEMO_MODE"] else view

    def role_required_if_configured(*roles):
        def decorate(view):
            return require_roles(*roles)(view) if firebase.db or not app.config["DEMO_MODE"] else view
        return decorate

    def public_complaint(row):
        private_fields = {
            "user_id",
            "private_location_reference",
            "media_reference",
            "assigned_authority",
        }
        return {key: value for key, value in row.items() if key not in private_fields}

    @app.get("/api/health")
    def health():
        return jsonify({
            "status": "ok",
            "firebase": "configured" if firebase.db else "not configured",
            "storage": "firestore" if isinstance(store, FirestoreStore) else "memory",
            "demo_mode": bool(app.config["DEMO_MODE"]),
            "ml": "available",
        })

    @app.get("/api/firebase-config")
    def firebase_web_config():
        config = {
            "apiKey": app.config["FIREBASE_WEB_API_KEY"],
            "authDomain": app.config["FIREBASE_AUTH_DOMAIN"],
            "projectId": app.config["FIREBASE_PROJECT_ID"],
            "appId": app.config["FIREBASE_APP_ID"],
            "messagingSenderId": app.config["FIREBASE_MESSAGING_SENDER_ID"],
            "storageBucket": app.config["FIREBASE_STORAGE_BUCKET"],
        }
        configured = bool(config["apiKey"] and config["authDomain"] and config["projectId"] and config["appId"])
        return jsonify({"configured": configured, "config": config if configured else None})

    @app.route("/api/users/me", methods=["GET", "PUT"])
    @require_auth(firebase)
    def user_profile():
        if request.method == "GET":
            profile = getattr(store, "users", {}).get(g.user_id)
            if isinstance(store, FirestoreStore):
                snapshot = store.db.collection("users").document(g.user_id).get()
                profile = snapshot.to_dict() if snapshot.exists else None
            return jsonify(profile or {"uid": g.user_id, "role": g.role})
        data = request.get_json(silent=True) or {}
        profile = store.save_user_profile(g.user_id, {
            "name": str(data.get("name", "")).strip()[:100],
            "email": g.firebase_claims.get("email", ""),
            "role": g.role,
            "preferred_language": str(data.get("preferred_language", "en"))[:10],
        })
        return jsonify(profile)

    @app.post("/api/complaints/analyze")
    def analyze_complaint():
        data = request.get_json(silent=True) or {}
        description = str(data.get("description", "")).strip()
        title = str(data.get("title", "")).strip()
        text = f"{title} {description}".strip()
        if len(text) < 5:
            return jsonify({"error": "Provide a more detailed complaint"}), 400
        urgency_result = urgency.predict(text)
        category_result = category.predict(text)
        matches = duplicate.find(text, data.get("category") or category_result["category"], data)
        return jsonify({
            "urgency": urgency_result,
            "category": category_result,
            "duplicates": matches,
        })

    @app.post("/api/complaints")
    @authenticated_if_configured
    def create_complaint():
        data = request.get_json(silent=True) or request.form.to_dict()
        required = ("title", "description", "country", "city")
        missing = [field for field in required if not str(data.get(field, "")).strip()]
        if missing:
            return jsonify({"error": "Missing required fields", "fields": missing}), 400
        data["title"] = str(data["title"]).strip()
        data["description"] = str(data["description"]).strip()
        if len(data["title"]) > 120 or len(data["description"]) > 3000:
            return jsonify({"error": "Title must be at most 120 characters and description at most 3000"}), 400
        for field, lower, upper in (
            ("public_latitude", -90, 90),
            ("public_longitude", -180, 180),
        ):
            value = data.get(field)
            if value not in (None, ""):
                try:
                    coordinate = float(value)
                except (TypeError, ValueError):
                    return jsonify({"error": f"{field} must be a valid coordinate"}), 400
                if not lower <= coordinate <= upper:
                    return jsonify({"error": f"{field} is outside the valid range"}), 400
        text = f"{data['title']} {data['description']}"
        urgency_result = urgency.predict(text)
        category_result = category.predict(text)
        matches = duplicate.find(text, data.get("category") or category_result["category"], data)
        categories = CategoryModel.CATEGORIES
        if data.get("category") and data["category"] not in categories:
            return jsonify({"error": "Unsupported complaint category"}), 400
        if matches:
            data["duplicate_matches"] = matches
        data["category"] = data.get("category") or category_result["category"]
        data["predicted_urgency"] = urgency_result["urgency"]
        data["model_confidence"] = urgency_result["confidence"]
        data["model_version"] = urgency_result["model_version"]
        data["user_id"] = g.user_id if firebase.db else (data.get("user_id") or "anonymous-demo")

        uploaded = request.files.get("media")
        media_path = None
        media_blob = None
        if uploaded and uploaded.filename:
            allowed_types = {
                "image/jpeg", "image/png", "image/webp", "video/mp4", "video/webm",
            }
            if uploaded.mimetype not in allowed_types:
                return jsonify({"error": "Media must be JPEG, PNG, WebP, MP4 or WebM"}), 400
            if firebase.db and not firebase.bucket:
                return jsonify({"error": "Private Firebase Storage bucket is not configured"}), 503

            signature = uploaded.stream.read(16)
            uploaded.stream.seek(0)
            valid = (
                (uploaded.mimetype == "image/jpeg" and signature.startswith(b"\xff\xd8\xff"))
                or (uploaded.mimetype == "image/png" and signature.startswith(b"\x89PNG\r\n\x1a\n"))
                or (uploaded.mimetype == "image/webp" and signature.startswith(b"RIFF") and signature[8:12] == b"WEBP")
                or (uploaded.mimetype == "video/mp4" and signature[4:8] == b"ftyp")
                or (uploaded.mimetype == "video/webm" and signature.startswith(b"\x1a\x45\xdf\xa3"))
            )
            if not valid:
                return jsonify({"error": "Uploaded media content does not match the declared file type"}), 400

            complaint_id = "CC-" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + uuid4().hex[:8].upper()
            filename = secure_filename(uploaded.filename)
            media_type = uploaded.mimetype
            content = uploaded.stream
            if media_type.startswith("image/"):
                try:
                    image = Image.open(uploaded.stream)
                    image.verify()
                    uploaded.stream.seek(0)
                    image = Image.open(uploaded.stream)
                    image.thumbnail((1600, 1600))
                    if "A" in image.getbands():
                        rgba = image.convert("RGBA")
                        background = Image.new("RGB", rgba.size, "white")
                        background.paste(rgba, mask=rgba.getchannel("A"))
                        image = background
                    else:
                        image = image.convert("RGB")
                    content = BytesIO()
                    image.save(content, format="JPEG", quality=82, optimize=True)
                    content.seek(0)
                    media_type = "image/jpeg"
                    filename = Path(filename).stem + ".jpg"
                except (UnidentifiedImageError, OSError, ValueError):
                    return jsonify({"error": "Image file is invalid or could not be processed"}), 400
            if firebase.bucket:
                media_reference = f"complaint-media/{complaint_id}/{uuid4().hex}_{filename}"
                try:
                    media_blob = firebase.bucket.blob(media_reference)
                    media_blob.upload_from_file(content, content_type=media_type)
                except Exception:
                    app.logger.exception("Complaint media upload failed")
                    return jsonify({"error": "Media could not be saved; complaint was not submitted"}), 503
            else:
                media_reference = f"{complaint_id}_{uuid4().hex}_{filename}"
                media_path = app.config["PRIVATE_UPLOAD_FOLDER"] / media_reference
                try:
                    with media_path.open("wb") as target:
                        target.write(content.read())
                except OSError:
                    app.logger.exception("Local complaint media write failed")
                    return jsonify({"error": "Media could not be saved; complaint was not submitted"}), 503
            data.update({
                "complaint_id": complaint_id,
                "media_reference": media_reference,
                "media_type": media_type,
            })

        try:
            complaint = store.create_complaint(data)
        except Exception:
            app.logger.exception("Complaint persistence failed")
            if media_blob:
                try:
                    media_blob.delete()
                except Exception:
                    app.logger.exception("Orphaned complaint media could not be removed")
            if media_path and media_path.exists():
                media_path.unlink()
            return jsonify({"error": "Complaint could not be saved; please try again"}), 503
        return jsonify({"complaint": public_complaint(complaint), "duplicates": matches}), 201

    @app.get("/api/complaints")
    def list_complaints():
        allowed_filters = {"q", "category", "urgency", "status", "city", "country"}
        filters = {key: value for key, value in request.args.items() if key in allowed_filters}
        try:
            limit = max(1, min(int(request.args.get("limit", 20)), 100))
            offset = max(0, int(request.args.get("offset", 0)))
        except ValueError:
            return jsonify({"error": "limit and offset must be integers"}), 400
        rows = store.list_complaints(filters, limit=limit, offset=offset)
        return jsonify({
            "complaints": [public_complaint(row) for row in rows],
            "total": store.count_complaints(filters),
            "offset": offset,
            "limit": limit,
        })

    @app.get("/api/users/me/complaints")
    @authenticated_if_configured
    def my_complaints():
        try:
            limit = max(1, min(int(request.args.get("limit", 20)), 100))
            offset = max(0, int(request.args.get("offset", 0)))
        except ValueError:
            return jsonify({"error": "limit and offset must be integers"}), 400
        user_id = g.user_id if hasattr(g, "user_id") else request.args.get("user_id", "")
        if not user_id:
            return jsonify({"error": "A demo user identity is required"}), 400
        filters = {"user_id": user_id}
        return jsonify({
            "complaints": store.list_complaints(filters, limit=limit, offset=offset),
            "total": store.count_complaints(filters),
            "offset": offset,
            "limit": limit,
        })

    @app.get("/api/complaints/<complaint_id>")
    def complaint_detail(complaint_id):
        complaint = store.get_complaint(complaint_id)
        if not complaint:
            return jsonify({"error": "Complaint not found"}), 404
        result = public_complaint(complaint)
        result["timeline"] = [{
            key: value for key, value in event.items() if key != "updated_by"
        } for event in store.get_timeline(complaint_id)]
        return jsonify(result)

    @app.get("/api/complaints/<complaint_id>/media")
    def complaint_media(complaint_id):
        complaint = store.get_complaint(complaint_id)
        if not complaint or not complaint.get("media_reference"):
            return jsonify({"error": "Complaint media not found"}), 404
        reference = complaint["media_reference"]
        if not reference.startswith("complaint-media/") and firebase.bucket:
            return jsonify({"error": "Invalid complaint media reference"}), 404
        if firebase.bucket:
            blob = firebase.bucket.blob(reference)
            if not blob.exists():
                return jsonify({"error": "Complaint media not found"}), 404
            response = send_file(
                BytesIO(blob.download_as_bytes()),
                mimetype=complaint.get("media_type", "application/octet-stream"),
                download_name=reference.rsplit("/", 1)[-1],
                as_attachment=False,
            )
        else:
            response = send_from_directory(
                str(app.config["PRIVATE_UPLOAD_FOLDER"]),
                reference,
                mimetype=complaint.get("media_type", "application/octet-stream"),
                as_attachment=False,
            )
        response.headers["Cache-Control"] = "public, max-age=300"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.post("/api/complaints/<complaint_id>/support")
    @authenticated_if_configured
    def toggle_support(complaint_id):
        data = request.get_json(silent=True) or {}
        user_id = g.user_id if firebase.db else str(data.get("user_id") or "anonymous-demo")
        result = store.toggle_support(complaint_id, user_id)
        if result is None:
            return jsonify({"error": "Complaint not found"}), 404
        return jsonify(result)

    @app.post("/api/complaints/<complaint_id>/status")
    @authenticated_if_configured
    @role_required_if_configured("government_authority", "super_admin")
    def update_status(complaint_id):
        data = request.get_json(silent=True) or {}
        status = data.get("status")
        if status not in {"Pending", "In Progress", "Resolved"}:
            return jsonify({"error": "Invalid status"}), 400
        complaint = store.get_complaint(complaint_id)
        if not complaint:
            return jsonify({"error": "Complaint not found"}), 404
        if firebase.db and g.role == "government_authority":
            application = store.get_authority_application_for_user(g.user_id)
            if (
                not application
                or application.get("verification_status") != "Approved"
                or not complaint_in_authority_jurisdiction(complaint, application)
            ):
                return jsonify({"error": "Complaint is outside your approved jurisdiction"}), 403
        result = store.update_status(
            complaint_id,
            status,
            g.user_id if firebase.db else (data.get("actor_id") or "demo-authority"),
            data.get("remarks", ""),
        )
        if result is None:
            return jsonify({"error": "Complaint not found"}), 404
        return jsonify({"timeline_entry": result})

    @app.get("/api/authority/complaints")
    @require_auth(firebase)
    @require_roles("government_authority", "super_admin")
    def authority_complaints():
        if g.role == "super_admin":
            rows = store.list_complaints(request.args.to_dict(), limit=100)
        else:
            application = store.get_authority_application_for_user(g.user_id)
            if application and application.get("verification_status") != "Approved":
                application = None
            if not application:
                return jsonify({"error": "No approved authority application is linked to this account"}), 403
            filters = request.args.to_dict()
            filters["country"] = application.get("country", "")
            rows = []
            seen = set()
            cities = application.get("jurisdiction_cities") or parse_jurisdiction_cities(
                application.get("geographic_jurisdiction")
            )
            for city in cities:
                scoped_filters = {**filters, "city": city}
                for row in store.list_complaints(scoped_filters, limit=100):
                    if (
                        row.get("complaint_id") not in seen
                        and complaint_in_authority_jurisdiction(row, application)
                    ):
                        seen.add(row.get("complaint_id"))
                        rows.append(row)
            rows.sort(key=lambda row: row.get("created_at", ""), reverse=True)
            rows = rows[:100]
        return jsonify({"complaints": [public_complaint(row) for row in rows], "total": len(rows)})

    @app.get("/api/analytics")
    def analytics():
        return jsonify(store.analytics())

    @app.post("/api/authority/applications")
    @authenticated_if_configured
    def authority_application():
        data = request.get_json(silent=True) or request.form.to_dict()
        data.pop("password", None)
        if firebase.db:
            data["user_id"] = g.user_id
            token_email = str(g.firebase_claims.get("email", "")).strip().lower()
            if not token_email or token_email != str(data.get("official_email", "")).strip().lower():
                return jsonify({"error": "Application email must match the authenticated Firebase account"}), 403
        if "government_id_reference" not in data:
            data["government_id_reference"] = ""
        required = (
            "full_name", "official_email", "department", "designation", "country",
            "government_id_reference", "geographic_jurisdiction", "department_contact",
        )
        missing = [field for field in required if not str(data.get(field, "")).strip()]
        if missing:
            return jsonify({"error": "Missing required fields", "fields": missing}), 400
        jurisdiction_cities = parse_jurisdiction_cities(data["geographic_jurisdiction"])
        if not jurisdiction_cities or len(jurisdiction_cities) > 20 or any(
            len(city) > 100 for city in jurisdiction_cities
        ):
            return jsonify({
                "error": "Enter 1 to 20 city names, separated by commas or semicolons",
            }), 400

        document_reference = None
        uploaded = request.files.get("government_proof")
        if uploaded:
            allowed = {"application/pdf", "image/jpeg", "image/png"}
            if uploaded.mimetype not in allowed:
                return jsonify({"error": "Government proof must be PDF, JPEG or PNG"}), 400
            if not uploaded.filename:
                return jsonify({"error": "Government proof filename is missing"}), 400
            signature = uploaded.stream.read(8)
            uploaded.stream.seek(0)
            valid_signature = (
                (uploaded.mimetype == "application/pdf" and signature.startswith(b"%PDF-"))
                or (uploaded.mimetype == "image/jpeg" and signature.startswith(b"\xff\xd8\xff"))
                or (uploaded.mimetype == "image/png" and signature.startswith(b"\x89PNG\r\n\x1a\n"))
            )
            if not valid_signature:
                return jsonify({"error": "The uploaded file content does not match its declared type"}), 400
            name = secure_filename(uploaded.filename)
            private_name = f"{uuid4().hex}_{name}"
            if firebase.db and not firebase.bucket:
                return jsonify({"error": "Private Firebase Storage bucket is not configured"}), 503
            if firebase.bucket:
                document_reference = f"government-verification/{uuid4().hex}/{private_name}"
                blob = firebase.bucket.blob(document_reference)
                blob.upload_from_file(uploaded.stream, content_type=uploaded.mimetype)
                blob.metadata = {"firebaseStorageDownloadTokens": ""}
                blob.patch()
            else:
                document_reference = private_name
                uploaded.save(app.config["PRIVATE_UPLOAD_FOLDER"] / document_reference)
        elif (
            firebase.db
            or not app.config["DEMO_MODE"]
            or not data.get("verification_document_reference")
        ):
            return jsonify({"error": "Government identity proof document is required"}), 400

        application_id = "AUTH-" + os.urandom(4).hex().upper()
        application = dict(data)
        application.update({
            "jurisdiction_cities": jurisdiction_cities,
            "application_id": application_id,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "verification_status": "Pending",
            "review_reason": None,
            "government_proof_submitted": uploaded is not None,
            "verification_document_reference": document_reference,
        })
        store.create_authority_application(application)
        store.append_audit_log({
            "actor_id": data.get("user_id") or "anonymous",
            "action": "authority_application_submitted",
            "target_id": application_id,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        return jsonify({"application": application}), 201

    @app.get("/api/authority/applications/<application_id>")
    def authority_application_status(application_id):
        app_row = store.get_authority_application(application_id)
        if not app_row:
            return jsonify({"error": "Application not found"}), 404
        return jsonify({
            "application_id": app_row["application_id"],
            "verification_status": app_row["verification_status"],
            "review_reason": app_row.get("review_reason"),
        })

    @app.post("/api/authority/session")
    @require_auth(firebase)
    @require_roles("government_authority")
    def authority_session():
        if not g.firebase_claims.get("email_verified"):
            return jsonify({"error": "Verify your official email before accessing the authority workspace"}), 403
        data = request.get_json(silent=True) or {}
        employee_reference = str(data.get("government_id_reference", "")).strip()
        application = store.get_authority_application_for_user(g.user_id)
        if not application or application.get("verification_status") != "Approved":
            return jsonify({"error": "No approved authority application is linked to this account"}), 403
        if employee_reference != application.get("government_id_reference"):
            return jsonify({"error": "Employee identification reference does not match"}), 403
        return jsonify({
            "authorized": True,
            "application_id": application["application_id"],
            "department": application["department"],
            "jurisdiction": application.get("geographic_jurisdiction", ""),
        })

    @app.get("/api/admin/authority-applications")
    @require_auth(firebase)
    @require_roles("super_admin")
    def list_authority_applications():
        return jsonify({"applications": [{
            "application_id": row["application_id"],
            "full_name": row.get("full_name"),
            "official_email": row.get("official_email"),
            "department": row.get("department"),
            "designation": row.get("designation"),
            "country": row.get("country"),
            "geographic_jurisdiction": row.get("geographic_jurisdiction"),
            "verification_status": row.get("verification_status"),
            "government_proof_submitted": row.get("government_proof_submitted", False),
            "review_reason": row.get("review_reason"),
        } for row in store.list_authority_applications()]})

    @app.get("/api/admin/authority-applications/<application_id>/proof")
    @require_auth(firebase)
    @require_roles("super_admin")
    def authority_application_proof(application_id):
        application = store.get_authority_application(application_id)
        if not application or not application.get("verification_document_reference"):
            return jsonify({"error": "Verification document not found"}), 404
        reference = application["verification_document_reference"]
        if firebase.bucket:
            blob = firebase.bucket.blob(reference)
            if not blob.exists():
                return jsonify({"error": "Verification document not found"}), 404
            return send_file(
                BytesIO(blob.download_as_bytes()),
                as_attachment=True,
                download_name=reference.rsplit("/", 1)[-1],
            )
        return send_from_directory(str(app.config["PRIVATE_UPLOAD_FOLDER"]), reference, as_attachment=True)

    @app.post("/api/admin/authority-applications/<application_id>/review")
    @require_auth(firebase)
    @require_roles("super_admin")
    def review_authority_application(application_id):
        application = store.get_authority_application(application_id)
        if not application:
            return jsonify({"error": "Application not found"}), 404
        data = request.get_json(silent=True) or {}
        status = data.get("verification_status")
        reason = str(data.get("review_reason", "")).strip()
        if status not in {"Under Review", "Approved", "Rejected", "Suspended"}:
            return jsonify({"error": "Invalid verification status"}), 400
        if status in {"Rejected", "Suspended"} and not reason:
            return jsonify({"error": "A review reason is required"}), 400
        application["verification_status"] = status
        application["review_reason"] = reason or None
        application["reviewer_id"] = g.user_id
        application["reviewed_at"] = datetime.now(timezone.utc).isoformat()
        if application.get("user_id"):
            try:
                user = firebase.auth.get_user(application["user_id"])
                claims = dict(user.custom_claims or {})
                if status == "Approved" and not user.email_verified:
                    return jsonify({"error": "The applicant must verify their official email before approval"}), 409
                claims["role"] = "government_authority" if status == "Approved" else "citizen"
                firebase.auth.set_custom_user_claims(application["user_id"], claims)
            except Exception:
                app.logger.exception("Failed to update authority role claim")
                return jsonify({"error": "Application status was not changed because role claims could not be updated"}), 500
        store.save_authority_application(application)
        store.append_audit_log({
            "actor_id": g.user_id,
            "action": "authority_application_reviewed",
            "target_id": application_id,
            "timestamp": application["reviewed_at"],
            "metadata": {"status": status, "reason": reason},
        })
        return jsonify({"application": {
            "application_id": application_id,
            "verification_status": status,
            "review_reason": reason or None,
        }})

    @app.get("/api/locations/search")
    def location_search():
        query = request.args.get("q", "").strip().lower()
        suggestions = [
            {"name": "Chennai", "state": "Tamil Nadu", "country": "India"},
            {"name": "Coimbatore", "state": "Tamil Nadu", "country": "India"},
            {"name": "Mumbai", "state": "Maharashtra", "country": "India"},
            {"name": "Bengaluru", "state": "Karnataka", "country": "India"},
            {"name": "London", "state": "England", "country": "United Kingdom"},
        ]
        if query:
            suggestions = [item for item in suggestions if query in item["name"].lower()]
        return jsonify({"locations": suggestions})

    @app.get("/api/notifications")
    @authenticated_if_configured
    def notifications():
        user_id = g.user_id if firebase.db or not app.config["DEMO_MODE"] else request.args.get("user_id", "")
        rows = store.get_notifications(user_id)
        return jsonify({"notifications": rows})

    @app.get("/")
    @app.get("/<path:filename>")
    def frontend_files(filename="index.html"):
        if filename == "":
            filename = "index.html"
        target = ROOT / "frontend" / filename
        if target.exists() and target.is_file():
            return send_from_directory(str(ROOT / "frontend"), filename)
        return send_from_directory(str(ROOT / "frontend"), "index.html")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "5000")),
        debug=os.getenv("FLASK_DEBUG", "false").strip().lower() == "true",
    )
