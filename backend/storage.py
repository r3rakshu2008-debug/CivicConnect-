from datetime import datetime, timezone
from math import isfinite
from threading import Lock
from uuid import uuid4


def aggregate_analytics(rows):
    summary = {
        "total": 0,
        "pending": 0,
        "in_progress": 0,
        "resolved": 0,
        "category_distribution": {},
        "urgency_distribution": {},
        "regional_distribution": {},
    }
    status_keys = {
        "Pending": "pending",
        "In Progress": "in_progress",
        "Resolved": "resolved",
    }
    for row in rows:
        summary["total"] += 1
        status_key = status_keys.get(row.get("status"))
        if status_key:
            summary[status_key] += 1
        for key, source in (
            ("category_distribution", "category"),
            ("urgency_distribution", "final_urgency"),
            ("regional_distribution", "city"),
        ):
            value = row.get(source) or "Unspecified"
            summary[key][value] = summary[key].get(value, 0) + 1
    total = summary["total"]
    summary["resolution_rate"] = summary["resolved"] / total if total else 0
    return summary


class MemoryStore:
    def __init__(self):
        self.lock = Lock()
        self.complaints = {}
        self.supports = {}
        self.authority_apps = {}
        self.notifications = {}
        self.status_history = {}
        self.audit_logs = []
        self.predictions = {}
        self.users = {}

    def create_complaint(self, data):
        now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        complaint_id = data.get("complaint_id") or (
            "CC-" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + uuid4().hex[:8].upper()
        )
        complaint = {
            "complaint_id": complaint_id,
            "user_id": data.get("user_id"),
            "title": data["title"],
            "description": data["description"],
            "category": data.get("category", "Other"),
            "country": data.get("country", ""),
            "state": data.get("state", ""),
            "district": data.get("district", ""),
            "city": data.get("city", ""),
            "locality": data.get("locality", ""),
            "media_reference": data.get("media_reference"),
            "media_type": data.get("media_type"),
            "public_latitude": self._generalize_coordinate(data.get("public_latitude")),
            "public_longitude": self._generalize_coordinate(data.get("public_longitude")),
            "predicted_urgency": data.get("predicted_urgency", "Low"),
            "final_urgency": data.get("predicted_urgency", "Low"),
            "model_confidence": data.get("model_confidence", 0.0),
            "model_version": data.get("model_version", "demo-v1"),
            "status": "Pending",
            "department_id": data.get("department_id"),
            "assigned_authority": None,
            "support_count": 0,
            "created_at": now,
            "updated_at": now,
        }
        with self.lock:
            self.complaints[complaint_id] = complaint
            self.status_history[complaint_id] = [{
                "previous_status": None,
                "new_status": "Pending",
                "updated_by": complaint["user_id"],
                "remarks": "Complaint submitted",
                "timestamp": complaint["created_at"],
            }]
        return complaint

    @staticmethod
    def _generalize_coordinate(value):
        if value in (None, ""):
            return None
        coordinate = float(value)
        if not isfinite(coordinate):
            raise ValueError("Coordinates must be finite numbers")
        return round(coordinate, 3)

    def get_complaint(self, complaint_id):
        return self.complaints.get(complaint_id)

    def list_complaints(self, filters=None, limit=None, offset=0):
        filters = filters or {}
        rows = list(self.complaints.values())
        for key in ("category", "urgency", "status", "city", "country", "user_id"):
            value = filters.get(key)
            if value:
                if key == "urgency":
                    rows = [r for r in rows if r.get("final_urgency") == value]
                else:
                    rows = [r for r in rows if str(r.get(key, "")).lower() == str(value).lower()]
        search = filters.get("q", "").lower()
        if search:
            rows = [
                r for r in rows
                if search in r["title"].lower() or search in r["description"].lower()
            ]
        rows.sort(key=lambda r: r["created_at"], reverse=True)
        if limit is not None:
            return rows[offset:offset + limit]
        return rows

    def count_complaints(self, filters=None):
        return len(self.list_complaints(filters))

    def get_timeline(self, complaint_id):
        return self.status_history.get(complaint_id, [])

    def create_authority_application(self, application):
        self.authority_apps[application["application_id"]] = application

    def get_authority_application(self, application_id):
        return self.authority_apps.get(application_id)

    def list_authority_applications(self):
        return list(self.authority_apps.values())

    def get_authority_application_for_user(self, user_id):
        return next((row for row in self.authority_apps.values() if row.get("user_id") == user_id), None)

    def save_authority_application(self, application):
        self.authority_apps[application["application_id"]] = application

    def append_audit_log(self, entry):
        self.audit_logs.append(entry)

    def get_notifications(self, user_id=""):
        return [row for row in self.notifications.values() if not user_id or row["user_id"] == user_id]

    def save_user_profile(self, user_id, profile):
        stored = {**profile, "uid": user_id}
        self.users[user_id] = stored
        return stored

    def analytics(self):
        return aggregate_analytics(self.complaints.values())

    def toggle_support(self, complaint_id, user_id):
        with self.lock:
            if complaint_id not in self.complaints:
                return None
            key = (complaint_id, user_id)
            removed = key in self.supports
            if removed:
                del self.supports[key]
            else:
                self.supports[key] = True
            count = sum(1 for cid, _ in self.supports if cid == complaint_id)
            self.complaints[complaint_id]["support_count"] = count
            return {"supported": not removed, "support_count": count}

    def update_status(self, complaint_id, status, user_id, remarks=""):
        with self.lock:
            complaint = self.complaints.get(complaint_id)
            if not complaint:
                return None
            previous = complaint["status"]
            complaint["status"] = status
            complaint["updated_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
            entry = {
                "previous_status": previous,
                "new_status": status,
                "updated_by": user_id,
                "remarks": remarks,
                "timestamp": complaint["updated_at"],
            }
            self.status_history.setdefault(complaint_id, []).append(entry)
            return entry


class FirestoreStore(MemoryStore):
    def __init__(self, db):
        super().__init__()
        self.db = db

    def create_complaint(self, data):
        complaint = super().create_complaint(data)
        complaint["search_tokens"] = sorted({
            token for token in (complaint["title"] + " " + complaint["description"]).lower().split()
            if len(token) > 2
        })
        from firebase_admin import firestore

        complaint_ref = self.db.collection("complaints").document(complaint["complaint_id"])
        history_ref = self.db.collection("status_history").document(uuid4().hex)
        stats_ref = self.db.collection("platform_stats").document("global")

        @firestore.transactional
        def persist(transaction):
            snapshot = stats_ref.get(transaction=transaction)
            stats = snapshot.to_dict() if snapshot.exists else {}
            for key, initial in (
                ("category_distribution", {}),
                ("urgency_distribution", {}),
                ("regional_distribution", {}),
            ):
                stats[key] = dict(stats.get(key, initial))
            stats["total"] = int(stats.get("total", 0)) + 1
            stats["pending"] = int(stats.get("pending", 0)) + 1
            for key, value in (
                ("category_distribution", complaint["category"]),
                ("urgency_distribution", complaint["final_urgency"]),
                ("regional_distribution", complaint["city"] or "Unspecified"),
            ):
                stats[key][value] = int(stats[key].get(value, 0)) + 1
            transaction.set(complaint_ref, complaint)
            transaction.set(history_ref, {
                "complaint_id": complaint["complaint_id"],
                **self.get_timeline(complaint["complaint_id"])[0],
            })
            transaction.set(stats_ref, stats)

        persist(self.db.transaction())
        return complaint

    def get_complaint(self, complaint_id):
        snapshot = self.db.collection("complaints").document(complaint_id).get()
        return snapshot.to_dict() if snapshot.exists else None

    def list_complaints(self, filters=None, limit=None, offset=0):
        filters = filters or {}
        query = self.db.collection("complaints")
        for field in ("category", "status", "city", "country", "user_id"):
            if filters.get(field):
                query = query.where(field, "==", filters[field])
        urgency = filters.get("urgency")
        if urgency:
            query = query.where("final_urgency", "==", urgency)
        search = filters.get("q", "").strip().lower()
        if search:
            tokens = [token for token in search.split() if len(token) > 2][:10]
            if tokens:
                query = query.where("search_tokens", "array_contains_any", tokens)
        query = query.order_by("created_at", direction="DESCENDING")
        if offset:
            query = query.offset(offset)
        query = query.limit(max(1, min(limit or 100, 100)))
        rows = [snapshot.to_dict() for snapshot in query.stream()]
        if search:
            rows = [
                row for row in rows
                if search in row["title"].lower() or search in row["description"].lower()
            ]
        return rows

    def count_complaints(self, filters=None):
        filters = filters or {}
        query = self.db.collection("complaints")
        for field in ("category", "status", "city", "country", "user_id"):
            if filters.get(field):
                query = query.where(field, "==", filters[field])
        if filters.get("urgency"):
            query = query.where("final_urgency", "==", filters["urgency"])
        if filters.get("q"):
            tokens = [token for token in filters["q"].lower().split() if len(token) > 2][:10]
            if tokens:
                query = query.where("search_tokens", "array_contains_any", tokens)
        aggregate = query.count().get()
        return aggregate[0][0].value

    def toggle_support(self, complaint_id, user_id):
        from firebase_admin import firestore

        complaint_ref = self.db.collection("complaints").document(complaint_id)
        support_ref = self.db.collection("supports").document(f"{complaint_id}_{user_id}")

        @firestore.transactional
        def toggle(transaction):
            complaint = complaint_ref.get(transaction=transaction)
            if not complaint.exists:
                return None
            support = support_ref.get(transaction=transaction)
            count = int(complaint.to_dict().get("support_count", 0))
            if support.exists:
                transaction.delete(support_ref)
                count = max(0, count - 1)
                supported = False
            else:
                transaction.set(support_ref, {
                    "complaint_id": complaint_id,
                    "user_id": user_id,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                })
                count += 1
                supported = True
            transaction.update(complaint_ref, {"support_count": count})
            return {"supported": supported, "support_count": count}

        return toggle(self.db.transaction())

    def update_status(self, complaint_id, status, user_id, remarks=""):
        from firebase_admin import firestore

        complaint_ref = self.db.collection("complaints").document(complaint_id)
        history_ref = self.db.collection("status_history").document(uuid4().hex)
        stats_ref = self.db.collection("platform_stats").document("global")

        @firestore.transactional
        def update(transaction):
            snapshot = complaint_ref.get(transaction=transaction)
            if not snapshot.exists:
                return None
            previous = snapshot.to_dict().get("status")
            stats_snapshot = stats_ref.get(transaction=transaction)
            stats = stats_snapshot.to_dict() if stats_snapshot.exists else {}
            timestamp = datetime.now(timezone.utc).isoformat()
            entry = {
                "complaint_id": complaint_id,
                "previous_status": previous,
                "new_status": status,
                "updated_by": user_id,
                "remarks": remarks,
                "timestamp": timestamp,
            }
            transaction.update(complaint_ref, {"status": status, "updated_at": timestamp})
            transaction.set(history_ref, entry)
            if previous != status:
                status_keys = {
                    "Pending": "pending",
                    "In Progress": "in_progress",
                    "Resolved": "resolved",
                }
                if previous in status_keys:
                    stats[status_keys[previous]] = max(0, int(stats.get(status_keys[previous], 0)) - 1)
                stats[status_keys[status]] = int(stats.get(status_keys[status], 0)) + 1
                transaction.set(stats_ref, stats, merge=True)
            return entry

        return update(self.db.transaction())

    def get_timeline(self, complaint_id):
        rows = self.db.collection("status_history").where(
            "complaint_id", "==", complaint_id
        ).order_by("timestamp").stream()
        return [row.to_dict() for row in rows]

    def create_authority_application(self, application):
        self.db.collection("authority_applications").document(
            application["application_id"]
        ).set(application)

    def get_authority_application(self, application_id):
        snapshot = self.db.collection("authority_applications").document(application_id).get()
        return snapshot.to_dict() if snapshot.exists else None

    def list_authority_applications(self):
        query = self.db.collection("authority_applications").order_by(
            "created_at", direction="DESCENDING"
        ).limit(100)
        return [row.to_dict() for row in query.stream()]

    def get_authority_application_for_user(self, user_id):
        rows = self.db.collection("authority_applications").where(
            "user_id", "==", user_id
        ).limit(1).stream()
        return next((row.to_dict() for row in rows), None)

    def save_authority_application(self, application):
        self.db.collection("authority_applications").document(
            application["application_id"]
        ).set(application)

    def append_audit_log(self, entry):
        self.db.collection("audit_logs").document().set(entry)

    def get_notifications(self, user_id=""):
        query = self.db.collection("notifications")
        if user_id:
            query = query.where("user_id", "==", user_id)
        return [row.to_dict() for row in query.order_by("created_at", direction="DESCENDING").limit(50).stream()]

    def save_user_profile(self, user_id, profile):
        reference = self.db.collection("users").document(user_id)
        reference.set(profile, merge=True)
        return {"uid": user_id, **profile}

    def analytics(self):
        snapshot = self.db.collection("platform_stats").document("global").get()
        stats = snapshot.to_dict() if snapshot.exists else {}
        total = int(stats.get("total", 0))
        resolved = int(stats.get("resolved", 0))
        return {
            "total": total,
            "pending": int(stats.get("pending", 0)),
            "in_progress": int(stats.get("in_progress", 0)),
            "resolved": resolved,
            "resolution_rate": resolved / total if total else 0,
            "category_distribution": stats.get("category_distribution", {}),
            "urgency_distribution": stats.get("urgency_distribution", {}),
            "regional_distribution": stats.get("regional_distribution", {}),
        }

    def rebuild_analytics(self):
        rows = (
            snapshot.to_dict() or {}
            for snapshot in self.db.collection("complaints").stream()
        )
        stats = aggregate_analytics(rows)
        stats.pop("resolution_rate")
        stats["recalculated_at"] = datetime.now(timezone.utc).isoformat()
        self.db.collection("platform_stats").document("global").set(stats)
        return self.analytics()
