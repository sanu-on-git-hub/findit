from fastapi import Header, HTTPException, status

from app.core.config import settings


def get_current_user_id(
    authorization: str | None = Header(default=None),
    x_demo_user: str | None = Header(default=None),
) -> str:
    """Resolve authenticated user ID from Firebase bearer token or local dev header."""
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        if settings.firebase_credentials_path:
            try:
                from firebase_admin import auth as firebase_auth

                decoded = firebase_auth.verify_id_token(token)
                return str(decoded["uid"])
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid or expired authentication token.",
                ) from exc
        if settings.app_env == "development" and token:
            return f"dev:{token[:32]}"

    if settings.app_env == "development":
        return x_demo_user or "demo-mumbai-commuter"

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required.",
    )
