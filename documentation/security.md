# Security

## Authentication

Frontend Firebase configuration identifies users. The Flask Firebase Admin SDK verifies bearer ID tokens and extracts custom claims. Roles must come from verified server-side token claims.

## Authorization

The intended role claims are:

- `citizen`
- `government_authority`
- `super_admin`

Citizen and authority sign-in use Firebase Email/Password. Authority applications require an authenticated Firebase identity, verified official email, employee reference, and private proof document. The application remains pending until administrator review. Approval assigns a server-side Firebase custom claim; the browser cannot grant roles.

Authority access is also restricted by department and geographic jurisdiction data. The local demo store does not represent a production authorization boundary.

## Data handling

Public complaint coordinates should be snapped or generalized. Media and government identity documents require server-side validation and private storage.

Public complaint API responses omit the citizen UID and status actor UID. Firestore client rules deny direct complaint and timeline access; API service credentials mediate public reads and redact private fields.

## Secrets

Service account JSON, API secrets and signing keys belong in environment variables or a secret manager, not frontend JavaScript or source control.

`DEMO_MODE=true` is only for local review. It uses volatile memory storage and disables authenticated role checks to make local sample workflows accessible. Never set it on a public deployment. With `DEMO_MODE=false`, write routes require a verified Firebase ID token; missing Firebase configuration is not treated as anonymous production access.
