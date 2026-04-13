"""
Authentication routes: login, register, logout.
"""
from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import login_required, login_user, logout_user, current_user
from werkzeug.security import check_password_hash, generate_password_hash

from webapp import models

bp = Blueprint("auth", __name__)


class UserObj:
    """Minimal flask-login compatible user object."""
    is_authenticated = True
    is_active        = True
    is_anonymous     = False

    def __init__(self, row):
        self.id    = row["id"]
        self.name  = row["name"]
        self.email = row["email"]
        self.plan  = row["plan"]

    def get_id(self):
        return str(self.id)


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    error = None
    if request.method == "POST":
        email    = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        row      = models.get_user_by_email(email)

        if row and check_password_hash(row["password"], password):
            login_user(UserObj(row), remember=True)
            return redirect(url_for("main.dashboard"))
        error = "Invalid email or password."

    return render_template("login.html", error=error)


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))

    error = None
    if request.method == "POST":
        name     = request.form.get("name", "").strip()
        email    = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm  = request.form.get("confirm", "")

        if not name or not email or not password:
            error = "All fields are required."
        elif password != confirm:
            error = "Passwords do not match."
        elif len(password) < 6:
            error = "Password must be at least 6 characters."
        elif models.get_user_by_email(email):
            error = "An account with this email already exists."
        else:
            uid = models.create_user(name, email, generate_password_hash(password))
            row = models.get_user_by_id(uid)
            login_user(UserObj(row), remember=True)
            return redirect(url_for("main.dashboard"))

    return render_template("register.html", error=error)


@bp.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("auth.login"))
