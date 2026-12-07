import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from backend.config import Config
from backend.firebase_service import FirebaseService


def main():
    parser = argparse.ArgumentParser(description="Set a trusted Firebase custom role claim.")
    parser.add_argument("uid", help="Firebase Authentication UID")
    parser.add_argument("role", choices=("citizen", "government_authority", "super_admin"))
    args = parser.parse_args()

    firebase = FirebaseService(
        Config.FIREBASE_PROJECT_ID,
        Config.FIREBASE_CREDENTIALS_JSON,
        Config.FIREBASE_STORAGE_BUCKET,
    )
    if not firebase.db:
        raise RuntimeError("Firebase Admin credentials and project configuration are required")

    user = firebase.auth.get_user(args.uid)
    if args.role == "government_authority" and not user.email_verified:
        raise RuntimeError("Verify the user's email before assigning government authority")
    claims = dict(user.custom_claims or {})
    claims["role"] = args.role
    firebase.auth.set_custom_user_claims(args.uid, claims)
    print(f"Assigned role '{args.role}' to Firebase UID {args.uid}")


if __name__ == "__main__":
    main()
