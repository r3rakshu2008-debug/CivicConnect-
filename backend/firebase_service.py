import os
import logging
from typing import Any, Dict, Optional

try:
    import firebase_admin
    from firebase_admin import credentials, firestore, auth, storage
except ImportError:
    firebase_admin = None


class FirebaseService:
    def __init__(
        self,
        project_id: Optional[str] = None,
        credentials_json: Optional[str] = None,
        storage_bucket: Optional[str] = None,
    ):
        self.db = None
        self.auth = auth if firebase_admin else None
        self.bucket = None
        if not firebase_admin:
            return
        if not (
            credentials_json
            or os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
            or project_id
        ):
            return

        try:
            if not firebase_admin._apps:
                credential = None
                if credentials_json:
                    from json import loads
                    credential = credentials.Certificate(loads(credentials_json))
                elif os.getenv("GOOGLE_APPLICATION_CREDENTIALS"):
                    credential = credentials.ApplicationDefault()
                if credential:
                    options = {}
                    if project_id:
                        options["projectId"] = project_id
                    if storage_bucket:
                        options["storageBucket"] = storage_bucket
                    firebase_admin.initialize_app(credential, options or None)
                else:
                    options = {}
                    if project_id:
                        options["projectId"] = project_id
                    if storage_bucket:
                        options["storageBucket"] = storage_bucket
                    firebase_admin.initialize_app(options=options or None)
            self.db = firestore.client()
            if storage_bucket:
                self.bucket = storage.bucket(storage_bucket)
        except Exception:
            logging.exception("Firebase Admin initialization failed")
            self.db = None

    def verify_token(self, id_token: str) -> Dict[str, Any]:
        if not self.auth:
            raise RuntimeError("Firebase Admin SDK is not configured")
        return self.auth.verify_id_token(id_token)

