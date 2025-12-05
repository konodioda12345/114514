from flask import Flask
from .config import Config
from .extensions import db, migrate, login_manager


def create_app():
    app = Flask(__name__, template_folder="../templates", static_folder="../static")
    app.config.from_object(Config)

    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)

    from .routes import bp as main_bp
    app.register_blueprint(main_bp)

    from .auth import bp as auth_bp
    app.register_blueprint(auth_bp, url_prefix="/auth")

    from .admin import bp as admin_bp
    app.register_blueprint(admin_bp, url_prefix="/admin")

    from .fetch import bp as fetch_bp
    app.register_blueprint(fetch_bp, url_prefix="/fetch")

    @app.context_processor
    def inject_settings():
        from .models import Setting
        s = Setting.query.first()
        return {"APP_NAME": s.app_name if s else "舆情分析系统", "APP_LOGO": s.logo_url if s else None}

    from .cli import register_cli
    register_cli(app)

    return app
