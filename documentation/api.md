# API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Service and configuration status |
| POST | `/api/complaints/analyze` | Category, urgency and duplicate analysis |
| POST | `/api/complaints` | Submit a complaint |
| GET | `/api/complaints` | Filter and paginate public complaints |
| GET | `/api/complaints/{id}` | Public complaint and timeline |
| POST | `/api/complaints/{id}/support` | Add or remove community support |
| POST | `/api/complaints/{id}/status` | Authority status update |
| GET | `/api/analytics` | Actual aggregate statistics |
| POST | `/api/authority/applications` | Submit verification application |
| GET | `/api/authority/applications/{id}` | Verification status |
| GET | `/api/locations/search` | Location autocomplete-compatible interface |
| GET | `/api/notifications` | Notification records |
