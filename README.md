# CivicConnect

CivicConnect is a global civic issue reporting and public infrastructure management platform.

## Stack

- HTML5, CSS3 and vanilla JavaScript
- Firebase Authentication and Cloud Firestore interfaces
- Flask and Firebase Admin SDK
- Scikit-learn, TF-IDF and Logistic Regression
- Leaflet.js and OpenStreetMap
- Chart.js

## Run locally

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python backend/app.py
```

Open `http://localhost:5000`.

The application has two intentionally different modes:

- **Local demo:** copy `.env.example` to `.env` and keep `DEMO_MODE=true`. Data is in-memory and disappears when the process restarts. Do not expose this mode publicly.
- **Configured deployment:** set `DEMO_MODE=false`, configure both Firebase web and Admin credentials, use Firestore plus a private Firebase Storage bucket, set a random `FLASK_SECRET` of at least 32 characters, and configure shared rate-limit storage (such as Redis). The app refuses to start if a required production integration is missing, rejects unauthenticated writes, and uses server-verified Firebase role claims.

## Environment

Copy `.env.example` to `.env`. For a persistent deployment, configure Firebase Authentication (Email/Password), Firebase Web configuration values, `FIREBASE_PROJECT_ID`, a private `FIREBASE_STORAGE_BUCKET`, and either `FIREBASE_CREDENTIALS_JSON` or `GOOGLE_APPLICATION_CREDENTIALS`.

Never commit service-account credentials.

To bootstrap the first super administrator, use a trusted backend environment and assign the claim by Firebase UID:

```powershell
python backend/set_role.py <firebase-uid> super_admin
```

Authority role claims are assigned by the administrator review operation only, after the applicant verifies their email. Citizens cannot set roles through profile updates.

If Firestore already contains complaint documents from before analytics rollups were enabled, run `python backend/backfill_analytics.py` to preview the rebuilt totals. Run with `--apply` during a write-maintenance window to persist the rollup.

## Test

```powershell
python -m pytest -q
```

## Train ML models

The bundled CSV is synthetic labelled data and must not be reported as real-world performance.

```powershell
python machine_learning/train_models.py urgency
python machine_learning/train_models.py category
```

Use a held-out split and classification reports before selecting or deploying a model. Replace synthetic data with properly licensed, labelled complaint records through a governed retraining process.

## Deployment

For a free Render web service, see [the Render deployment guide](documentation/deployment.md#render-free-web-service). Configure Firebase and shared Redis environment variables in Render; the Blueprint deliberately keeps their values out of the repository.

For Google Cloud Run, see [the deployment guide](documentation/deployment.md#google-cloud-run). The container runs Gunicorn as a non-root user. Keep demo mode disabled, store `FLASK_SECRET` and `RATELIMIT_STORAGE_URI` in Secret Manager, and grant the Cloud Run service account access to Firebase services and those secrets.

## Security

- Firebase custom role claims must be issued server-side.
- Citizens cannot grant authority or administrator roles.
- Authority and administrator APIs must validate signed Firebase ID tokens.
- Verification documents require private storage and administrator-only access.
- Public complaint coordinates must be generalized.
- Deploy `firestore.rules` and the composite indexes required by production queries.
