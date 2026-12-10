import json

import firebase_admin
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from firebase_admin import auth, credentials
from firebase_admin.exceptions import FirebaseError


class InvalidFirebaseIdToken(Exception):
    pass


class FirebaseAuthUnavailable(Exception):
    pass


class FirebaseUserNotFound(Exception):
    pass


def _firebase_app():
    try:
        return firebase_admin.get_app()
    except ValueError:
        pass

    project_id = settings.FIREBASE_PROJECT_ID
    service_account_json = settings.FIREBASE_SERVICE_ACCOUNT_JSON
    if not project_id or not service_account_json:
        raise ImproperlyConfigured(
            "Set FIREBASE_PROJECT_ID and FIREBASE_SERVICE_ACCOUNT_JSON."
        )

    try:
        service_account = json.loads(service_account_json)
    except json.JSONDecodeError as exc:
        raise ImproperlyConfigured(
            "FIREBASE_SERVICE_ACCOUNT_JSON must contain valid JSON."
        ) from exc

    if not isinstance(service_account, dict) or service_account.get("project_id") != project_id:
        raise ImproperlyConfigured(
            "FIREBASE_PROJECT_ID must match the service account project_id."
        )

    try:
        certificate = credentials.Certificate(service_account)
        return firebase_admin.initialize_app(
            certificate,
            {"projectId": project_id},
        )
    except ValueError:
        try:
            return firebase_admin.get_app()
        except ValueError as exc:
            raise ImproperlyConfigured(
                "Firebase Admin could not initialize its application."
            ) from exc


def verify_firebase_id_token(id_token):
    try:
        return auth.verify_id_token(
            id_token,
            app=_firebase_app(),
            check_revoked=True,
        )
    except (
        auth.InvalidIdTokenError,
        auth.ExpiredIdTokenError,
        auth.RevokedIdTokenError,
        auth.UserDisabledError,
    ) as exc:
        raise InvalidFirebaseIdToken from exc
    except FirebaseError as exc:
        raise FirebaseAuthUnavailable from exc


def get_firebase_user(uid):
    try:
        return auth.get_user(uid, app=_firebase_app())
    except auth.UserNotFoundError as exc:
        raise FirebaseUserNotFound from exc
    except FirebaseError as exc:
        raise FirebaseAuthUnavailable from exc
