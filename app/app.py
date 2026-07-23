import os

from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, session, url_for

from firebase_config import (
    AccountNotFoundError,
    AuthError,
    EmptyFieldError,
    IncorrectPasswordError,
    InvalidEmailFormatError,
    authenticate_user,
    get_dashboard_summary,
    get_parent_profile,
)

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-only-not-secure")

AUTH_ERROR_MESSAGES = {
    "EMPTY_FIELD": "Please enter both your username/email and password.",
    "INVALID_EMAIL_FORMAT": "That email address doesn't look right.",
    "INCORRECT_PASSWORD": "Incorrect password. Please try again.",
    "ACCOUNT_NOT_FOUND": "We couldn't find an account with that email.",
}


@app.route("/", methods=["GET", "POST"])
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")

    try:
        result = authenticate_user(email, password)
    except AuthError as error:
        flash(AUTH_ERROR_MESSAGES.get(error.code, str(error)), "error")
        return render_template("login.html", email=email), 400

    session["uid"] = result["uid"]
    session["email"] = result["email"]
    return redirect(url_for("dashboard"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
def dashboard():
    uid = session.get("uid")
    if not uid:
        flash("Please sign in to continue.", "error")
        return redirect(url_for("login"))

    profile = get_parent_profile(uid) or {}
    summary = get_dashboard_summary(uid)

    return render_template(
        "dashboard.html",
        user_name=profile.get("fullName", "there"),
        child_count=len(summary["children"]),
        unread_message_count=summary["unread_message_count"],
        unread_notification_count=summary["unread_notification_count"],
    )


@app.route("/enroll")
def enroll():
    return render_template("coming_soon.html", page_title="Enrol Now")


@app.route("/my-child")
def my_child():
    return render_template("coming_soon.html", page_title="My Child")


@app.route("/attendance")
def attendance():
    return render_template("coming_soon.html", page_title="Attendance")


@app.route("/messages")
def messages():
    return render_template("coming_soon.html", page_title="Messages")


@app.route("/notifications")
def notifications():
    return render_template("coming_soon.html", page_title="Notifications")


if __name__ == "__main__":
    app.run(debug=True)

    import os

import firebase_admin
import requests
from firebase_admin import credentials, firestore

FIREBASE_WEB_API_KEY = os.environ.get("FIREBASE_WEB_API_KEY", "")
SERVICE_ACCOUNT_PATH = os.environ.get(
    "FIREBASE_SERVICE_ACCOUNT_PATH", "firebase-service-account.json"
)

SIGN_IN_URL = (
    "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword"
    f"?key={FIREBASE_WEB_API_KEY}"
)

_app = None


class AuthError(Exception):
    code = "AUTH_ERROR"


class EmptyFieldError(AuthError):
    code = "EMPTY_FIELD"


class InvalidEmailFormatError(AuthError):
    code = "INVALID_EMAIL_FORMAT"


class IncorrectPasswordError(AuthError):
    code = "INCORRECT_PASSWORD"


class AccountNotFoundError(AuthError):
    code = "ACCOUNT_NOT_FOUND"


def init_firebase_admin():
    global _app
    if _app is None:
        if os.path.exists(SERVICE_ACCOUNT_PATH):
            cred = credentials.Certificate(SERVICE_ACCOUNT_PATH)
        else:
            cred = credentials.ApplicationDefault()
        _app = firebase_admin.initialize_app(cred)
    return _app


def get_firestore_client():
    init_firebase_admin()
    return firestore.client()


def authenticate_user(email, password):
    if not email or not password:
        raise EmptyFieldError("Email and password are required.")

    if "@" not in email or "." not in email.split("@")[-1]:
        raise InvalidEmailFormatError("Enter a valid email address.")

    response = requests.post(
        SIGN_IN_URL,
        json={"email": email, "password": password, "returnSecureToken": True},
        timeout=10,
    )
    payload = response.json()

    if response.ok:
        return {
            "uid": payload["localId"],
            "id_token": payload["idToken"],
            "email": payload["email"],
        }

    firebase_error = payload.get("error", {}).get("message", "")
    if firebase_error in ("EMAIL_NOT_FOUND", "USER_NOT_FOUND"):
        raise AccountNotFoundError("No account exists for this email.")
    if firebase_error in ("INVALID_PASSWORD", "INVALID_LOGIN_CREDENTIALS"):
        raise IncorrectPasswordError("Incorrect password.")
    if firebase_error == "INVALID_EMAIL":
        raise InvalidEmailFormatError("Enter a valid email address.")
    raise AuthError(firebase_error or "Unable to sign in.")


def get_parent_profile(uid):
    doc = get_firestore_client().collection("parents").document(uid).get()
    return doc.to_dict() if doc.exists else None


def get_dashboard_summary(parent_id):
    db = get_firestore_client()

    children_query = (
        db.collection("children").where("parentID", "==", parent_id).stream()
    )
    children = [c.to_dict() for c in children_query]

    unread_messages = (
        db.collection("messages")
        .where("parentID", "==", parent_id)
        .where("read", "==", False)
        .stream()
    )
    unread_notifications = (
        db.collection("notifications")
        .where("parentID", "==", parent_id)
        .where("read", "==", False)
        .stream()
    )

    return {
        "children": children,
        "unread_message_count": len(list(unread_messages)),
        "unread_notification_count": len(list(unread_notifications)),
    }