# Architecture

The frontend is a set of semantic HTML pages sharing CSS and JavaScript modules. Flask serves the frontend and JSON APIs. The MemoryStore provides a transparent local development fallback; Firestore is the production target.

## Collections

- `users`
- `complaints`
- `authority_applications`
- `departments`
- `supports`
- `status_history`
- `notifications`
- `audit_logs`
- `model_predictions`

## Privacy boundary

Public complaint documents contain generalized location fields only. Private locations, citizen contact details, government employee references and verification documents are excluded from public API records.
