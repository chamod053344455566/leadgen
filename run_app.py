"""
Entry point: python run_app.py → http://localhost:5000
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from flask import Flask, redirect, url_for
from flask_login import LoginManager

from webapp import models
from webapp.auth import UserObj, bp as auth_bp
from webapp.routes import bp as main_bp

app = Flask(__name__, template_folder="templates", static_folder="static")
app.secret_key = os.environ.get("SECRET_KEY", "change-me-in-production-32chars!!")

# Flask-Login
login_manager = LoginManager(app)
login_manager.login_view = "auth.login"
login_manager.login_message = ""


@login_manager.user_loader
def load_user(uid):
    row = models.get_user_by_id(int(uid))
    return UserObj(row) if row else None


app.register_blueprint(auth_bp)
app.register_blueprint(main_bp)

import json
@app.template_filter('fromjson')
def fromjson_filter(s):
    try:
        return json.loads(s)
    except Exception:
        return []

models.init_db()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"\n  LeadGen running → http://localhost:{port}\n")
    app.run(debug=False, threaded=True, host="0.0.0.0", port=port)
