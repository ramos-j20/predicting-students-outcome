# my_app/__init__.py
import os

from bson import ObjectId
from db import mongo  # Make sure this imports a PyMongo instance
from flask import Flask
from flask_login import LoginManager
from flask_wtf import CSRFProtect


def create_app():
    """Create and configure the Flask application."""
    app = Flask(__name__)

    @app.template_filter('datetime_format')
    def datetime_format(value, format='%Y-%m-%d %H:%M'):
        if value is None:
            return ""
        return value.strftime(format)
    
    # Configuration
    app.config.update(
        SECRET_KEY=os.getenv('SECRET_KEY', 'dev-key-123'),
        MONGO_URI=os.getenv(
            "MONGO_URI",
            "mongodb+srv://admin:@88QeiMsjW5FAt7J5.mongodb.net/yourdb?retryWrites=true&w=majority"
        ),
        DEBUG=True
    )

    csrf = CSRFProtect(app)
    csrf.init_app(app)

    # Initialize extensions
    mongo.init_app(app)

    # Flask-Login setup
    login_manager = LoginManager()
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'

    @login_manager.user_loader
    def load_user(user_id):
        from .models import User  # Local import to avoid circular dependencies
        user_data = mongo.db.users.find_one({"_id": ObjectId(user_id)})
        if user_data:
            return User(user_data)
        return None

    # Register blueprints
    from .auth.routes import auth_bp
    app.register_blueprint(auth_bp)

    from .main.routes import main_bp
    app.register_blueprint(main_bp)

    return app