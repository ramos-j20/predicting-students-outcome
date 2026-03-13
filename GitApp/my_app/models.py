# my_app/models.py

from bson.objectid import ObjectId
from db import mongo  # Or wherever your MongoDB connection is
from flask_login import UserMixin


class User(UserMixin):
    """
    Minimal user model. We assume all users are teachers by default,
    so there's no separate 'role' or 'admin' concept.
    """
    def __init__(self, user_data):
        self.id = str(user_data.get('_id', ''))
        self.email = user_data.get('email', '')
        self.password_hash = user_data.get('password', '')
        self.api_token = user_data.get('api_token', '')
        self.project_id = user_data.get('project_id', '')
    
    def get_id(self):
        return self.id

def load_user(user_id):
    """
    Loads user from MongoDB by _id and returns a User object.
    Required by Flask-Login.
    """
    user_data = mongo.users.find_one({'_id': ObjectId(user_id)})
    if user_data:
        return User(user_data)
    return None
