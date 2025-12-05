from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import login_user, logout_user, current_user
from .models import User, Role
from .extensions import db


bp = Blueprint("auth", __name__)


@bp.route("/login", methods=["GET"], strict_slashes=False)
def login():
    return render_template("auth/login.html")


@bp.route("/login", methods=["POST"], strict_slashes=False)
def login_post():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    remember = request.form.get("remember") == "on"

    user = User.query.filter_by(username=username).first()
    if not user or not user.check_password(password):
        flash("用户名或密码错误")
        return redirect(url_for("auth.login"))

    if not user.is_active:
        flash("账户已停用")
        return redirect(url_for("auth.login"))

    login_user(user, remember=remember)
    return redirect(url_for("main.index"))


@bp.route("/logout", methods=["GET"], strict_slashes=False)
def logout():
    logout_user()
    return redirect(url_for("auth.login"))


@bp.route("/register", methods=["POST"], strict_slashes=False)
def register():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    confirm = request.form.get("confirm", "")
    if not username or not password or password != confirm:
        flash("注册信息不完整或两次密码不一致")
        return redirect(url_for("auth.login"))
    if User.query.filter_by(username=username).first():
        flash("用户名已存在")
        return redirect(url_for("auth.login"))
    role = Role.query.filter_by(name="user").first()
    if not role:
        role = Role(name="user")
        db.session.add(role)
        db.session.flush()
    user = User(username=username, role=role)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    flash("注册成功，请登录")
    return redirect(url_for("auth.login"))
