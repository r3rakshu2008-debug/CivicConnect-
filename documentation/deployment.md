# Deployment

## Temporary ideathon hosting

Use a Python host that supports Flask and set `PORT`, `FLASK_SECRET`, Firebase variables and allowed origins. Deploy the WSGI app `backend.app:app`. Set `DEMO_MODE=false`, configure Firebase Web and Admin credentials, and use Cloud Firestore with a private Storage bucket. Deploy `firestore.rules`, `storage.rules` and `firestore.indexes.json`.

The process filesystem is temporary. Local complaint records and uploads may disappear after a restart. Use Firestore and private object storage for durable production behavior.

The local demo explicitly uses in-memory storage. A configured server uses Firestore and transactional support/status updates. Do not expose local demo mode publicly. With `DEMO_MODE=false`, startup fails with the names of missing Firebase, storage, secret, or shared rate-limit settings rather than silently serving an incomplete production setup.

Authority access is limited to exact city and country matches. Review existing authority applications and replace descriptive jurisdiction text with exact city names before enabling their workspaces.

## Render free web service

The project root contains a Render Blueprint (`render.yaml`) for the existing Flask application. Connect the GitHub repository in Render and choose **New → Blueprint**; Render will build with `requirements.txt`, start `gunicorn backend.app:app`, and check `/api/health`.

The Blueprint sets `DEMO_MODE=false`, generates `FLASK_SECRET`, and provisions a private free Render Key Value instance for shared rate-limit storage. Configure these Firebase values in the Render dashboard:

- Firebase Admin service-account JSON in `FIREBASE_CREDENTIALS_JSON` (Render environment variable marked secret).
- Firebase Web app values, project ID, and private storage bucket.
- Firebase Email/Password Authentication, Firestore, private Storage, rules, and indexes.

The app intentionally refuses to start until production integrations are configured. The Render free filesystem is ephemeral, so Firestore and Firebase Storage are required for persistent reports and private evidence. Free Key Value has limited capacity and no data persistence; rate-limit counters can reset when it restarts. Free web services may sleep when idle; waking can take time. Render's included free services do not make Firebase usage free, and provider quotas or charges may apply.

Once deployed, add the Render hostname to Firebase Authentication's authorized domains and verify `/api/health` reports `demo_mode: false`, `storage: firestore`, and Firebase configured. Bootstrap the first administrator only after verifying the deployed service and account.

## Google Cloud Run

Cloud Run serves the frontend and API from one public HTTPS service. Public access only opens the web service; production write routes still require Firebase authentication and server-verified roles.

1. Install the Google Cloud CLI, sign in with `gcloud auth login`, and select a Google Cloud project with billing enabled. Enable Cloud Run, Cloud Build, Artifact Registry, Secret Manager, Firestore, and Firebase Authentication APIs.
2. Create and configure the Firebase project: enable Email/Password sign-in, create Firestore and a private Storage bucket, and deploy `firestore.rules`, `storage.rules`, and `firestore.indexes.json`.
3. Create a runtime service account. Grant it only the access needed for Firestore, Firebase Authentication custom claims, the private Storage bucket, and Secret Manager access to the two runtime secrets.
4. In Secret Manager, create `civicconnect-flask-secret` with a random value of at least 32 characters and `civicconnect-rate-limit-uri` with the TLS Redis URL from a shared Redis provider. Do not put either value in source code or `.env`.
5. From the project root, deploy with the script below. It sets `DEMO_MODE=false` on Cloud Run; keep the local `.env` in demo mode.

   ```powershell
   .\deployment\deploy-cloud-run.ps1 `
     -ProjectId "YOUR_GOOGLE_CLOUD_PROJECT_ID" `
     -Region "asia-south1" `
     -RuntimeServiceAccount "civicconnect-runtime@YOUR_GOOGLE_CLOUD_PROJECT_ID.iam.gserviceaccount.com" `
     -FirebaseStorageBucket "YOUR_PRIVATE_BUCKET" `
     -FirebaseWebApiKey "YOUR_FIREBASE_WEB_API_KEY" `
     -FirebaseAuthDomain "YOUR_PROJECT.firebaseapp.com" `
     -FirebaseAppId "YOUR_FIREBASE_APP_ID" `
     -FirebaseMessagingSenderId "YOUR_SENDER_ID"
   ```

   The deploy script uses the current project source (the `.gcloudignore` excludes local `.env`, uploads, and private identity evidence), configures public HTTPS access, and references secrets by Secret Manager name. It does not upload service-account JSON; Cloud Run uses its runtime service account credentials.
6. Add the generated `*.run.app` hostname to Firebase Authentication's authorized domains. Visit the generated URL and confirm `/api/health` reports `demo_mode: false`, `storage: firestore`, and Firebase configured.
7. Bootstrap the first administrator from a trusted environment with `python backend/set_role.py <firebase-uid> super_admin`, then verify citizen sign-in, authority application review, private-proof access, and complaint persistence.

Cloud Run, Redis, Firestore, Storage, and network usage may incur charges. Set budgets and service limits before deploying. The script is intentionally not run automatically: this workspace has no `gcloud` login, Firebase project credentials, or deployment authorization.

## Firebase

1. Create a Firebase project.
2. Enable Email/Password Authentication.
3. Create a Cloud Firestore database.
4. Add server-side custom claims for verified roles.
5. Deploy `firestore.rules`.
6. Configure Firebase Admin credentials only on the backend.
7. Configure Firebase Web app values and enable Email/Password authentication.
8. Configure a private Storage bucket for government identity proof documents.
9. Run `python backend/set_role.py <firebase-uid> super_admin` from a trusted environment to bootstrap the first administrator.
10. Configure Flask-Limiter with shared production storage.
11. Deploy `storage.rules` to block direct client access to uploaded evidence; Flask streams it only through protected routes.
12. If migrating existing complaint records, run `python backend/backfill_analytics.py` and review the dry-run output. Run it with `--apply` during a write-maintenance window to rebuild `platform_stats/global`.

## Free-tier limitations

Authentication, Firestore, file storage and hosting quotas vary by region and provider plan. Check provider dashboards and billing limits before publishing.
