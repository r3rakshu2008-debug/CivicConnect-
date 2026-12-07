from io import BytesIO
from PIL import Image
import pytest

from backend.authority_scope import complaint_in_authority_jurisdiction
from backend.app import create_app
from backend.storage import aggregate_analytics


def test_authority_scope_requires_exact_city_and_country_matches():
    application = {
        "country": "India",
        "geographic_jurisdiction": "North Chennai; Tiruvallur",
    }
    assert complaint_in_authority_jurisdiction(
        {"country": " india ", "city": "North Chennai"}, application
    )
    assert not complaint_in_authority_jurisdiction(
        {"country": "India", "city": "Chennai"}, application
    )
    assert not complaint_in_authority_jurisdiction(
        {"country": "Sri Lanka", "city": "North Chennai"}, application
    )


def test_analytics_aggregation_handles_legacy_incomplete_records():
    summary = aggregate_analytics([
        {"status": "Resolved", "category": "Roads", "final_urgency": "High", "city": "Chennai"},
        {"status": "Pending", "category": "Roads", "final_urgency": "High", "city": "Chennai"},
        {"status": "Unknown"},
    ])
    assert summary["total"] == 3
    assert summary["pending"] == 1
    assert summary["resolved"] == 1
    assert summary["resolution_rate"] == 1 / 3
    assert summary["category_distribution"] == {"Roads": 2, "Unspecified": 1}
    assert summary["regional_distribution"] == {"Chennai": 2, "Unspecified": 1}


def test_health_endpoint():
    app = create_app({"DEMO_MODE": True})
    client = app.test_client()
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json["status"] == "ok"


def test_complaint_submission_and_retrieval():
    app = create_app({"DEMO_MODE": True})
    client = app.test_client()
    response = client.post("/api/complaints", json={
        "title": "Large pothole near bus stop",
        "description": "A large pothole is damaging vehicles on the public road.",
        "country": "India",
        "city": "Chennai",
        "public_latitude": 13.0827,
        "public_longitude": 80.2707,
    })
    assert response.status_code == 201
    complaint = response.json["complaint"]
    assert complaint["complaint_id"].startswith("CC-")
    assert complaint["status"] == "Pending"

    detail = client.get("/api/complaints/" + complaint["complaint_id"])
    assert detail.status_code == 200
    assert detail.json["timeline"][0]["new_status"] == "Pending"


def test_public_complaint_hides_owner_and_generalizes_location():
    app = create_app({"DEMO_MODE": True})
    client = app.test_client()
    response = client.post("/api/complaints", json={
        "title": "Public park light is broken",
        "description": "A public park light has been broken for several days.",
        "country": "India",
        "city": "Chennai",
        "user_id": "private-user-123",
        "public_latitude": 13.082712,
        "public_longitude": 80.270789,
    })
    complaint_id = response.json["complaint"]["complaint_id"]
    public = client.get("/api/complaints/" + complaint_id).json
    assert "user_id" not in public
    assert public["public_latitude"] == 13.083
    assert public["public_longitude"] == 80.271
    assert "updated_by" not in public["timeline"][0]


def test_production_mode_requires_authentication_for_writes():
    app = create_app({"DEMO_MODE": False, "TESTING": True})
    client = app.test_client()
    response = client.post("/api/complaints", json={})
    assert response.status_code == 401


def test_production_mode_fails_closed_without_integrations(monkeypatch):
    class UnconfiguredFirebase:
        db = None
        bucket = None

    monkeypatch.setattr("backend.app.FirebaseService", lambda *args: UnconfiguredFirebase())
    with pytest.raises(RuntimeError, match="FIREBASE_STORAGE_BUCKET"):
        create_app({"DEMO_MODE": False})


def test_authority_application_cannot_skip_uploaded_proof_in_production(monkeypatch):
    class AuthenticatedFirebase:
        db = object()
        bucket = None

        def verify_token(self, _token):
            return {
                "uid": "authority-user",
                "role": "citizen",
                "email": "officer@government.example",
            }

    firebase = AuthenticatedFirebase()
    monkeypatch.setattr("backend.app.FirebaseService", lambda *args: firebase)
    app = create_app({"DEMO_MODE": False, "TESTING": True})
    response = app.test_client().post(
        "/api/authority/applications",
        headers={"Authorization": "Bearer test-token"},
        json={
            "full_name": "Test Officer",
            "official_email": "officer@government.example",
            "department": "Public Works",
            "designation": "Engineer",
            "country": "India",
            "department_contact": "123456789",
            "government_id_reference": "EMP-100",
            "geographic_jurisdiction": "Chennai",
            "department_contact": "123456789",
            "verification_document_reference": "client-supplied-placeholder.pdf",
        },
    )
    assert response.status_code == 400
    assert "identity proof" in response.json["error"]


def test_duplicate_lookup_does_not_reject():
    app = create_app({"DEMO_MODE": True})
    client = app.test_client()
    client.post("/api/complaints", json={
        "title": "Streetlight broken",
        "description": "The streetlight near the main market is broken.",
        "country": "India",
        "city": "Chennai",
    })
    response = client.post("/api/complaints/analyze", json={
        "title": "Streetlight damaged",
        "description": "The streetlight near the market is damaged.",
        "country": "India",
        "city": "Chennai",
    })
    assert response.status_code == 200
    assert "duplicates" in response.json


def test_authority_application_requires_fields():
    app = create_app({"DEMO_MODE": True})
    client = app.test_client()
    response = client.post("/api/authority/applications", json={"full_name": "Test"})
    assert response.status_code == 400
    assert "fields" in response.json


def test_authority_application_requires_identity_proof():
    app = create_app({"DEMO_MODE": True})
    client = app.test_client()
    response = client.post("/api/authority/applications", json={
        "full_name": "Test Officer",
        "official_email": "officer@government.example",
        "department": "Public Works",
        "designation": "Engineer",
        "country": "India",
        "department_contact": "123456789",
        "government_id_reference": "EMP-100",
        "geographic_jurisdiction": "Chennai",
    })
    assert response.status_code == 400
    assert "identity proof" in response.json["error"]


def test_authority_login_rejects_pending_application():
    app = create_app({"DEMO_MODE": True})
    client = app.test_client()
    created = client.post("/api/authority/applications", json={
        "full_name": "Test Officer",
        "official_email": "officer@government.example",
        "department": "Public Works",
        "designation": "Engineer",
        "country": "India",
        "department_contact": "123456789",
        "government_id_reference": "EMP-100",
        "geographic_jurisdiction": "Chennai",
        "verification_document_reference": "stored-private-placeholder.pdf",
    })
    assert created.status_code == 201
    login = client.post("/api/authority/session", json={
        "government_id_reference": "EMP-100",
    })
    assert login.status_code == 401
    assert "error" in login.json


def test_firebase_web_config_is_not_fabricated():
    app = create_app({"DEMO_MODE": True})
    response = app.test_client().get("/api/firebase-config")
    assert response.status_code == 200
    assert response.json["configured"] is False
    assert response.json["config"] is None


def test_optional_image_is_compressed_and_served(tmp_path):
    image = BytesIO()
    Image.new("RGB", (40, 30), color=(30, 120, 90)).save(image, format="PNG")
    image.seek(0)
    app = create_app({
        "DEMO_MODE": True,
        "PRIVATE_UPLOAD_FOLDER": tmp_path,
    })
    response = app.test_client().post("/api/complaints", data={
        "title": "Damaged public path",
        "description": "A damaged path needs repair near the public park.",
        "country": "India",
        "city": "Chennai",
        "media": (image, "issue.png", "image/png"),
    }, content_type="multipart/form-data")
    assert response.status_code == 201
    complaint_id = response.json["complaint"]["complaint_id"]
    assert response.json["complaint"]["media_type"] == "image/jpeg"
    media_response = app.test_client().get(f"/api/complaints/{complaint_id}/media")
    assert media_response.status_code == 200
    assert media_response.mimetype == "image/jpeg"
