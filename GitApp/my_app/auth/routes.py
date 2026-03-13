from datetime import datetime

from bson import ObjectId
from db import mongo
from flask import (Blueprint, flash, get_flashed_messages, redirect,
                   render_template, request, url_for)
from flask_login import current_user, login_required, login_user, logout_user
from my_app.data.processing import update_gitlab_data
from my_app.models import User
from werkzeug.security import check_password_hash, generate_password_hash

auth_bp = Blueprint('auth', __name__, template_folder='templates')

# Login route using email and password
@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        try:
            email = request.form.get('email', '').lower().strip()
            password = request.form.get('password', '')

            # Validate input
            if not email or not password:
                flash('Email and password are required.', 'error')
                return render_template('auth/login.html', email=email)

            print(f"Login attempt for email: {email}")

            # Find the user by email in MongoDB
            user_data = mongo.db.users.find_one({"email": email})

            if not user_data:
                print(f"Email not found: {email}")
                flash('Invalid email or password.', 'error')
                return render_template('auth/login.html', email=email)

            if not check_password_hash(user_data['password'], password):
                print(f"Invalid password for email: {email}")
                flash('Invalid email or password.', 'error')
                return render_template('auth/login.html', email=email)

            # Create user object and log them in
            user = User(user_data)
            login_user(user, remember=request.form.get('remember', False))
            print(f"User authenticated successfully: {user.email}")
            
            # Always redirect to GitLab setup after login
            return redirect(url_for('auth.setup_gitlab'))
            
        except Exception as e:
            print(f"Login error: {str(e)}")
            flash('An error occurred during login. Please try again.', 'error')
            return render_template('auth/login.html', email=email)

    # GET request
    return render_template('auth/login.html')

# GitLab setup route after successful login
@auth_bp.route('/setup_gitlab', methods=['GET', 'POST'])
@login_required
def setup_gitlab():
    if request.method == 'POST':
        api_token = request.form.get('api_token', '').strip()
        project_id = request.form.get('project_id', '').strip()
        project_name = request.form.get('project_name', '').strip()

        # Validate required fields
        if not api_token or not project_id:
            flash('API token and Project ID are required.', 'error')
            return render_template('auth/API_ID.html')

        try:
            # Update user's GitLab configuration in MongoDB
            mongo.db.users.update_one(
                {'_id': ObjectId(current_user.get_id())},
                {'$set': {
                    'api_token': api_token,
                    'project_id': project_id,
                    'project_name': project_name,
                    'updated_at': datetime.utcnow(),
                    # Mark data as not fetched yet (which will trigger a fetch on first dashboard access)
                    'data_fetched': False
                }}
            )

            # Show loading screen first
            return render_template('auth/loading.html')

        except Exception as e:
            flash(f'Error saving GitLab configuration: {str(e)}', 'error')
            print(f"Error saving GitLab configuration: {str(e)}")
            return render_template('auth/API_ID.html')

    # GET request: show the GitLab setup form
    return render_template('auth/API_ID.html')

@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        email = request.form.get('email', '').lower().strip()
        password = request.form.get('password', '')
        confirm_password = request.form.get('confirm_password', '')

        # Basic validation
        if not email or not password or not confirm_password:
            flash('All fields are required.', 'error')
            return render_template('auth/register.html', email=email)

        if password != confirm_password:
            flash('Passwords do not match.', 'error')
            return render_template('auth/register.html', email=email)

        # Check if email exists in authorized emails list
        valid_email = mongo.db.UserEmail.find_one({'email': email})
        if not valid_email:
            flash('This email is not authorized to register.', 'error')
            return render_template('auth/register.html', email=email)

        # Check if email is already registered
        existing_user = mongo.db.users.find_one({'email': email})
        if existing_user:
            flash('Email is already registered.', 'error')
            return render_template('auth/register.html', email=email)

        hashed_password = generate_password_hash(password)

        # Insert new user into DB
        try:
            mongo.db.users.insert_one({
                'email': email,
                'password': hashed_password,
                'created_at': datetime.utcnow()
            })
            print(f"Successfully registered user with email: {email}")
            flash('Registration successful! You can now log in.', 'success')
            return redirect(url_for('auth.login'))
        except Exception as e:
            print(f"Error registering user: {str(e)}")
            flash('An error occurred during registration.', 'error')
            return render_template('auth/register.html', email=email)

    # GET request
    return render_template('auth/register.html')

# Logout route
@auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'success')
    return redirect(url_for('auth.login'))