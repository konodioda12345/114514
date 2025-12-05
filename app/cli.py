from flask import current_app
from .extensions import db
from .models import Role, User, Setting


def register_cli(app):
    @app.cli.command("init-data")
    def init_data():
        if not Role.query.filter_by(name="admin").first():
            db.session.add(Role(name="admin"))
        if not Role.query.filter_by(name="user").first():
            db.session.add(Role(name="user"))
        db.session.commit()
        admin_role = Role.query.filter_by(name="admin").first()
        if not User.query.filter_by(username="admin").first():
            u = User(username="admin", role=admin_role)
            u.set_password("admin123")
            db.session.add(u)
        if not Setting.query.first():
            db.session.add(Setting())
        db.session.commit()

    @app.cli.command("set-app-name")
    def set_app_name():
        s = Setting.query.first()
        if not s:
            s = Setting(app_name="舆情分析系统")
            db.session.add(s)
        else:
            s.app_name = "舆情分析系统"
        db.session.commit()
