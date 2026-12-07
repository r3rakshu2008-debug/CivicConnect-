import argparse
import json
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

load_dotenv(ROOT / ".env")

from backend.config import Config
from backend.firebase_service import FirebaseService
from backend.storage import FirestoreStore


def main():
    parser = argparse.ArgumentParser(
        description="Rebuild the Firestore platform analytics rollup from complaint records."
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write the rebuilt rollup. Without this flag, print a dry-run summary.",
    )
    args = parser.parse_args()

    if Config.DEMO_MODE:
        parser.error("Analytics backfill requires DEMO_MODE=false.")
    firebase = FirebaseService(
        Config.FIREBASE_PROJECT_ID,
        Config.FIREBASE_CREDENTIALS_JSON,
        Config.FIREBASE_STORAGE_BUCKET,
    )
    if not firebase.db:
        parser.error("Firebase Admin could not connect; check project and credentials.")

    store = FirestoreStore(firebase.db)
    if args.apply:
        summary = store.rebuild_analytics()
        print("Analytics rollup rebuilt.")
    else:
        from backend.storage import aggregate_analytics

        rows = (
            snapshot.to_dict() or {}
            for snapshot in firebase.db.collection("complaints").stream()
        )
        summary = aggregate_analytics(rows)
        print("Dry run only. Re-run with --apply to write this rollup.")
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
