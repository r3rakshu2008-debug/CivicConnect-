from functools import wraps
from flask import request, g, jsonify


def require_auth(firebase):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            header = request.headers.get("Authorization", "")
            if not header.startswith("Bearer "):
                return jsonify({"error": "Authentication required"}), 401
            try:
                claims = firebase.verify_token(header.split(" ", 1)[1])
            except Exception:
                return jsonify({"error": "Invalid or expired authentication token"}), 401
            g.firebase_claims = claims
            g.user_id = claims.get("uid")
            g.role = claims.get("role", "citizen")
            return view(*args, **kwargs)
        return wrapped
    return decorator


def require_roles(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            role = getattr(g, "role", None)
            if role not in roles:
                return jsonify({"error": "Insufficient permissions"}), 403
            return view(*args, **kwargs)
        return wrapped
    return decorator
