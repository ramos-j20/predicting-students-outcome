import os
import uuid
from datetime import datetime
from pathlib import Path

import joblib
import pandas as pd
from bson import ObjectId
from db import mongo
from flask import (Blueprint, current_app, flash, redirect, render_template,
                   request, session, url_for)
from flask_login import current_user, login_required
from flask_wtf import FlaskForm
from flask_wtf.csrf import CSRFError
from my_app.data.processing import update_gitlab_data
from sklearn.preprocessing import StandardScaler

main_bp = Blueprint('main', __name__, template_folder='templates')


@main_bp.route('/home')
@main_bp.route('/')
def index():
    return render_template('home/home.html')

@main_bp.before_request
@login_required
def ensure_gitlab_setup():
    user_data = mongo.db.users.find_one({'_id': ObjectId(current_user.get_id())})
    if not user_data or not user_data.get('project_id'):
        flash('Please configure your GitLab settings first', 'warning')
        return redirect(url_for('auth.setup_gitlab'))
    
@main_bp.route('/dashboard')
@login_required
def dashboard():
    try:
        # Get user data and setup URL
        user_data = mongo.db.users.find_one({'_id': ObjectId(current_user.get_id())})
        setup_gitlab_url = url_for('auth.setup_gitlab')

        if not user_data:
            flash('No user data found. Please log in again.', 'danger')
            return render_template('home/dashboard.html', stats={}, setup_gitlab_url=setup_gitlab_url)

        # Get GitLab configuration
        api_token = user_data.get('api_token')
        project_id = user_data.get('project_id')
        project_name = user_data.get('project_name')

        if not api_token or not project_id:
            flash('Please set up your GitLab details first!', 'warning')
            return render_template('home/dashboard.html', stats={}, setup_gitlab_url=setup_gitlab_url)

        # Only fetch data if it hasn't been fetched yet
        if not user_data.get('data_fetched', False):
            try:
                update_gitlab_data(api_token, int(project_id))
                # Mark that data has been fetched
                mongo.db.users.update_one(
                    {'_id': ObjectId(current_user.get_id())},
                    {'$set': {'data_fetched': True}}
                )
                print(f"Successfully fetched new data for project {project_id}")
            except Exception as e:
                print(f"Error fetching new data: {str(e)}")
                flash('Error updating GitLab data', 'warning')

        # Aggregate stats from MongoDB (pipeline remains unchanged)
        pipeline = [
            {
                '$match': {
                    'ProjectID': int(project_id)
                }
            },
            {
                '$group': {
                    '_id': None,
                    'total_students': {'$addToSet': '$gitlab_key'},
                    'total_commits': {'$sum': {'$ifNull': ['$num_commits', 0]}},
                    'total_issues': {'$sum': {'$ifNull': ['$num_issues', 0]}},
                    'total_merge_requests': {'$sum': {'$ifNull': ['$num_merge_requests', 0]}},
                    'total_lines_changed': {'$sum': {'$ifNull': ['$total_lines_changed', 0]}}
                }
            }
        ]
        result = list(mongo.db.student_metrics.aggregate(pipeline))
        print(f"MongoDB aggregation result: {result}")

        if result:
            stats = {
                'total_students': len(result[0]['total_students']),
                'total_commits': result[0]['total_commits'],
                'total_issues': result[0]['total_issues'],
                'total_merge_requests': result[0]['total_merge_requests'],
                'total_lines_changed': result[0]['total_lines_changed']
            }
        else:
            stats = {
                'total_students': 0,
                'total_commits': 0,
                'total_issues': 0,
                'total_merge_requests': 0,
                'total_lines_changed': 0
            }

        # Get last update timestamp
        timestamp_doc = mongo.db.IdStamp.find_one({'ProjectID': int(project_id)})
        last_updated = timestamp_doc.get('Timestamp') if timestamp_doc else None

        return render_template(
            'home/dashboard.html',
            stats=stats,
            setup_gitlab_url=setup_gitlab_url,
            project_name=project_name,
            last_updated=last_updated
        )

    except Exception as e:
        print(f"Dashboard error: {str(e)}")
        flash(f'Error loading dashboard: {str(e)}', 'danger')
        return render_template('home/dashboard.html', stats={}, setup_gitlab_url=setup_gitlab_url)


# Relative path for models
models_dir = Path(__file__).parent.parent.parent / "models"


try:
    grade_model = joblib.load(os.path.join(models_dir, 'grade_model.pkl'))
    pass_fail_model = joblib.load(os.path.join(models_dir, 'pass_fail_model.pkl'))
    performance_model = joblib.load(os.path.join(models_dir, 'performance_model.pkl'))
    scaler = joblib.load(os.path.join(models_dir, 'scaler.pkl'))
except Exception as e:
    print(f"Error loading models: {e}")
    raise

def predict_student_performance(input_data, scaler):
    try:
        columns = ['num_commits', 'total_lines_added', 'total_lines_deleted', 'total_lines_changed',
                   'num_merge_requests', 'num_open_mrs', 'num_issues', 'num_open_issues']
        input_df = pd.DataFrame(input_data, columns=columns)
        input_scaled = scaler.transform(input_df)
        input_df = pd.DataFrame(input_scaled, columns=input_df.columns)
        grade_pred = grade_model.predict(input_df)[0]
        pass_fail_pred = pass_fail_model.predict(input_df)[0]
        performance_pred = performance_model.predict(input_df)[0]
        if pass_fail_pred == 'Fail' and grade_pred >= 10:
            grade_pred = 9.5
        elif pass_fail_pred == 'Pass' and grade_pred < 10:
            grade_pred = 10.5
        return {
            'Predicted Final Grade': float(grade_pred),
            'Predicted Pass/Fail': pass_fail_pred,
            'Predicted Performance': performance_pred
        }
    except Exception as e:
        raise Exception(f"Error during prediction: {e}")

@main_bp.route('/student_analysis', methods=['GET', 'POST'])
@login_required
def student_analysis():
    form = FlaskForm()
    try:
        # Required to link to API setup page
        setup_gitlab_url = url_for('auth.setup_gitlab')

        # Get current user's project data
        user_data = mongo.db.users.find_one({'_id': ObjectId(current_user.get_id())})
        if not user_data or not user_data.get('project_id'):
            flash('Please configure your GitLab settings first', 'warning')
            return redirect(url_for('auth.setup_gitlab'))

        project_id = int(user_data['project_id'])
        project_name = user_data.get('project_name', 'Unknown Project')

        # Fetch all students for this project
        students = list(mongo.db.student_metrics.find({'ProjectID': project_id}))
        selected_student = None
        prediction = None

        if request.method == 'POST':
            if not form.validate_on_submit():
                flash('Invalid form submission. Please try again.', 'error')
                return render_template(
                    'main/student_analysis.html',
                    form=form,
                    students=students,
                    selected_student=selected_student,
                    prediction=prediction,
                    project_name=project_name
                )

            gitlab_key = request.form.get('gitlab_key')
            if not gitlab_key:
                flash('Please select a student to analyze', 'warning')
                return render_template(
                    'main/student_analysis.html',
                    form=form,
                    students=students,
                    selected_student=selected_student,
                    prediction=prediction,
                    project_name=project_name
                )

            # Find the selected student
            selected_student = mongo.db.student_metrics.find_one({
                'gitlab_key': gitlab_key,
                'ProjectID': project_id
            })
            if not selected_student:
                flash('The selected student was not found. Please ensure they exist.', 'error')
                return render_template(
                    'main/student_analysis.html',
                    form=form,
                    students=students,
                    selected_student=selected_student,
                    prediction=prediction,
                    project_name=project_name
                )
            
            if selected_student.get('last_activity'):
                try:
                    # In case last_activity is stored as a string, convert it to datetime
                    last_activity_dt = selected_student['last_activity']
                    if isinstance(last_activity_dt, str):
                        last_activity_dt = datetime.fromisoformat(last_activity_dt)
                    selected_student['formatted_last_activity'] = last_activity_dt.strftime('%Y-%m-%d %H:%M:%S')
                except Exception as ex:
                    print(f"Error formatting last activity: {ex}")
                    selected_student['formatted_last_activity'] = selected_student.get('last_activity')

            # Prepare input data for prediction
            input_data = [[
                selected_student.get('num_commits', 0),
                selected_student.get('total_lines_added', 0),
                selected_student.get('total_lines_deleted', 0),
                selected_student.get('total_lines_changed', 0),
                selected_student.get('num_merge_requests', 0),
                selected_student.get('num_open_mrs', 0),
                selected_student.get('num_issues', 0),
                selected_student.get('num_open_issues', 0)
            ]]

            try:
                # Call prediction function
                prediction_result = predict_student_performance(input_data, scaler)
                prediction = {
                    'Predicted Final Grade': round(prediction_result['Predicted Final Grade'], 2),
                    'Predicted Performance': prediction_result['Predicted Performance'],
                    'Predicted Pass/Fail': prediction_result['Predicted Pass/Fail']
                }
                flash(f"Performance prediction completed for {selected_student.get('display_username', gitlab_key)}.", 'info')
            except Exception as e:
                print(f"[DEBUG] Prediction error for student {gitlab_key}: {str(e)}")
                prediction = {'error': f"Prediction failed: {str(e)}"}
                flash(f"Failed to predict performance for {selected_student.get('display_username', gitlab_key)}: {str(e)}", 'danger')

        return render_template(
            'main/student_analysis.html',
            form=form,
            students=students,
            selected_student=selected_student,
            prediction=prediction,
            project_name=project_name
        )

    except Exception as e:
        print(f"[DEBUG] Student analysis error: {str(e)}")
        flash(f'An unexpected error occurred: {str(e)}. Please try again later.', 'danger')
        return render_template(
            'main/student_analysis.html',
            form=form,
            students=[],
            selected_student=None,
            prediction=None,
            project_name='Error Loading Project'
        )

@main_bp.route('/group_analysis', methods=['GET', 'POST'])
@login_required
def group_analysis():
    form = FlaskForm()
    try:
        # Required to link to API setup page
        setup_gitlab_url = url_for('auth.setup_gitlab')

        # Get current user's project data
        user_data = mongo.db.users.find_one({'_id': ObjectId(current_user.get_id())})
        if not user_data or not user_data.get('project_id'):
            flash('Please configure your GitLab settings first', 'warning')
            return redirect(setup_gitlab_url)

        project_id = int(user_data['project_id'])
        project_name = user_data.get('project_name', 'Unknown Project')

        # Fetch all groups for this project
        groups = list(mongo.db.groups.find({'ProjectID': project_id}))

        # Initialize empty data for GET or if form fails
        group_data = []
        selected_group_id = None

        # Check form submission
        if request.method == 'POST':
            # First check if the form is valid (mostly ensures a valid CSRF token)
            if not form.validate_on_submit():
                flash('Invalid form submission. Please try again.', 'error')
                return render_template(
                    'main/group_analysis.html',
                    form=form,
                    groups=groups,
                    group_data=group_data,
                    project_name=project_name,
                    selected_group_id=selected_group_id,
                    setup_gitlab_url=setup_gitlab_url
                )

            # Retrieve the group ID from the form
            group_id = request.form.get('GroupID')
            if not group_id:
                flash('Please select a group to analyze', 'warning')
                return render_template(
                    'main/group_analysis.html',
                    form=form,
                    groups=groups,
                    group_data=group_data,
                    project_name=project_name,
                    selected_group_id=selected_group_id,
                    setup_gitlab_url=setup_gitlab_url
                )

            selected_group_id = group_id
            group = mongo.db.groups.find_one({'GroupID': group_id, 'ProjectID': project_id})
            if not group:
                flash('The selected group was not found. Please ensure it exists.', 'error')
                return render_template(
                    'main/group_analysis.html',
                    form=form,
                    groups=groups,
                    group_data=group_data,
                    project_name=project_name,
                    selected_group_id=selected_group_id,
                    setup_gitlab_url=setup_gitlab_url
                )

            # Build predictions for each member
            group_data = []
            missing_students = []
            for gitlab_key in group['members']:
                print(f"[DEBUG] Querying student_metrics for gitlab_key: {gitlab_key}, ProjectID: {project_id}")
                student = mongo.db.student_metrics.find_one({
                    'gitlab_key': gitlab_key,
                    'ProjectID': project_id
                })
                print(f"[DEBUG] Student data for {gitlab_key}: {student}")
                if student:
                    # Prepare the input data for your model
                    input_data = [[
                        student.get('num_commits', 0),
                        student.get('total_lines_added', 0),
                        student.get('total_lines_deleted', 0),
                        student.get('total_lines_changed', 0),
                        student.get('num_merge_requests', 0),
                        student.get('num_open_mrs', 0),
                        student.get('num_issues', 0),
                        student.get('num_open_issues', 0)
                    ]]
                    print(f"[DEBUG] Input data for {gitlab_key}: {input_data}")
                    try:
                        # Call your prediction function
                        prediction = predict_student_performance(input_data, scaler)
                        group_data.append({
                            'gitlab_username': student.get('display_username', gitlab_key),
                            'num_commits': student.get('num_commits', 0),
                            'num_issues': student.get('num_issues', 0),
                            'num_merge_requests': student.get('num_merge_requests', 0),
                            'grade': round(prediction['Predicted Final Grade'], 2),
                            'performance': prediction['Predicted Performance'],
                            'pass_fail': prediction['Predicted Pass/Fail']
                        })
                    except Exception as e:
                        print(f"[DEBUG] Prediction error for student {gitlab_key}: {str(e)}")
                        missing_students.append(gitlab_key)
                else:
                    missing_students.append(gitlab_key)

            # Flash success or warning based on results
            if group_data:
                flash(f'Analysis completed for {len(group_data)} students in {group.get("GroupName", "the group")}.', 'info')  # Changed from 'success' to 'info'
                if missing_students:
                    flash(f'No metrics found for students: {", ".join(missing_students)}. Check data availability.', 'warning')
            else:
                flash('No student metrics available for this group. Please update the data.', 'warning')

        # Render the template (GET or POST)
        return render_template(
            'main/group_analysis.html',
            form=form,
            groups=groups,
            group_data=group_data,
            project_name=project_name,
            selected_group_id=selected_group_id,
            setup_gitlab_url=setup_gitlab_url
        )

    except Exception as e:
        print(f"[DEBUG] Group analysis error: {str(e)}")
        flash(f'An unexpected error occurred: {str(e)}. Please try again later.', 'danger')
        return render_template(
            'main/group_analysis.html',
            form=form,
            groups=[],
            project_name='Error Loading Project',
            group_data=[],
            selected_group_id=None,
            setup_gitlab_url=setup_gitlab_url
        )



@main_bp.route('/save_snapshot', methods=['POST'])
@login_required
def save_snapshot():
    form = FlaskForm()
    try:
        if not form.validate_on_submit():
            flash('Invalid form submission.', 'error')
            return redirect(url_for('main.group_analysis'))

        group_id = request.form.get('group_id')
        snapshot_name = request.form.get('snapshot_name')

        if not group_id or not snapshot_name:
            flash('Missing required fields', 'error')
            return redirect(url_for('main.group_analysis'))

        # Look up the group
        group = mongo.db.groups.find_one({'GroupID': group_id})
        if not group:
            flash('Group not found.', 'error')
            return redirect(url_for('main.group_analysis'))

        # Build the snapshot with group name
        snapshot_doc = {
            'SnapshotID': str(uuid.uuid4()),
            'name': snapshot_name,
            'timestamp': datetime.utcnow(),
            'GroupID': group_id,
            'GroupName': group.get('GroupName', 'Unknown Group'),  # Added group name
            'ProjectID': group['ProjectID'],
            'metrics': []
        }

        print(f"Creating snapshot for group: {group.get('GroupName')}")  # Debug print

        # Calculate predictions and gather metrics for each member
        for member in group['members']:
            student = mongo.db.student_metrics.find_one({
                'gitlab_key': member,
                'ProjectID': group['ProjectID']
            })
            
            if student:
                try:
                    # Prepare input data for prediction
                    input_data = [[
                        student.get('num_commits', 0),
                        student.get('total_lines_added', 0),
                        student.get('total_lines_deleted', 0),
                        student.get('total_lines_changed', 0),
                        student.get('num_merge_requests', 0),
                        student.get('num_open_mrs', 0),
                        student.get('num_issues', 0),
                        student.get('num_open_issues', 0)
                    ]]
                    
                    # Get prediction
                    prediction = predict_student_performance(input_data, scaler)
                    
                    # Add to snapshot metrics
                    snapshot_doc['metrics'].append({
                        'gitlab_key': member,
                        'display_username': student.get('display_username', member),  # Added display name
                        'predicted_grade': round(prediction['Predicted Final Grade'], 2)
                    })
                except Exception as e:
                    print(f"Prediction error for student {member}: {str(e)}")
                    continue

        try:
            # Insert the new snapshot
            result = mongo.db.snapshots.insert_one(snapshot_doc)
            
            if result.inserted_id:
                print(f"Snapshot created with ID: {result.inserted_id}")
                flash(f'Snapshot saved successfully for group {group.get("GroupName")}!', 'success')
            else:
                flash('Failed to save snapshot', 'error')
                
        except Exception as db_error:
            print(f"Database error: {str(db_error)}")
            flash('Error saving to database', 'error')

        return redirect(url_for('main.group_analysis'))

    except Exception as e:
        print(f"Save snapshot error: {str(e)}")
        flash('An error occurred while saving the snapshot.', 'error')
        return redirect(url_for('main.group_analysis'))



@main_bp.route('/create_group', methods=['GET', 'POST'])
@login_required
def create_group():
    try:
        # Required to link to API setup page
        setup_gitlab_url = url_for('auth.setup_gitlab')
        
        # Get current user's project data
        user_data = mongo.db.users.find_one({'_id': ObjectId(current_user.get_id())})
        if not user_data or not user_data.get('project_id'):
            flash('Please configure your GitLab settings first', 'warning')
            return redirect(url_for('auth.setup_gitlab'))

        project_id = int(user_data.get('project_id'))
        project_name = user_data.get('project_name', 'Unknown Project')
        
        # Get all students for this project
        students = list(mongo.db.student_metrics.find(
            {'ProjectID': project_id},
            {'gitlab_key': 1, 'display_username': 1, '_id': 0}
        ))

        if not students:
            flash('No students found for this project.', 'warning')
            return render_template('main/create_group.html', 
                                students=[], 
                                project_name=project_name)

        if request.method == 'POST':
            group_name = request.form.get('group_name')
            selected_keys = request.form.getlist('gitlab_keys')

            if not group_name or not selected_keys:
                flash('Group name and at least one student are required', 'warning')
                return render_template('main/create_group.html', 
                                    students=students,
                                    project_name=project_name,
                                    setup_gitlab_url=setup_gitlab_url )

            # Check if group name already exists
            existing_group = mongo.db.groups.find_one({
                'GroupName': group_name,
                'ProjectID': project_id
            })

            if existing_group:
                flash('A group with this name already exists', 'warning')
                return render_template('main/create_group.html', 
                                    students=students,
                                    project_name=project_name,
                                    setup_gitlab_url=setup_gitlab_url)

            # Create new group
            group_doc = {
                'GroupID': str(uuid.uuid4()),  # Added unique GroupID
                'GroupName': group_name,
                'ProjectID': project_id,
                'members': selected_keys,
                'created_at': datetime.utcnow(),
                'created_by': str(current_user.get_id())
            }
            
            try:
                mongo.db.groups.insert_one(group_doc)
                flash('Group created successfully!', 'success')
                return redirect(url_for('main.group_analysis'))
            except Exception as e:
                flash(f'Error creating group: {str(e)}', 'danger')
                return render_template('main/create_group.html', 
                                    students=students,
                                    project_name=project_name,
                                    setup_gitlab_url=setup_gitlab_url)

        return render_template('main/create_group.html', 
                            students=students,
                            project_name=project_name,
                            setup_gitlab_url=setup_gitlab_url)

    except Exception as e:
        print(f"Create group error: {str(e)}")  # Added debug print
        flash(f'Error: {str(e)}', 'danger')
        return render_template('main/create_group.html', 
                            students=[],
                            project_name='Error Loading Project',
                            setup_gitlab_url=setup_gitlab_url)


@main_bp.route('/compare_records', methods=['GET', 'POST'])
@login_required
def compare_records():
    form = FlaskForm()
    try:
        # Required to link to API setup page
        setup_gitlab_url = url_for('auth.setup_gitlab')
        
        user_data = mongo.db.users.find_one({'_id': ObjectId(current_user.get_id())})
        project_id = int(user_data['project_id'])
        project_name = user_data.get('project_name', 'Current Project')

        # Debug user project_id
        print(f"[DEBUG] User project_id: {project_id}")

        # Debug all student_metrics for the project
        students = mongo.db.student_metrics.find({'ProjectID': project_id})
        student_keys = [s['gitlab_key'] for s in students]
        print(f"[DEBUG] All student keys in student_metrics: {student_keys}")
        for student in students:
            print(f"[DEBUG] Student record: {student}")

        groups = list(mongo.db.groups.find(
            {'ProjectID': project_id},
            {'GroupID': 1, 'GroupName': 1, '_id': 0}
        ))

        selected_group = None
        group_snapshots = []
        snapshot = None
        current_predictions = []
        comparison_data = None

        if request.method == 'POST':
            if not form.validate_on_submit():
                flash('Invalid form submission.', 'error')
                return render_template(
                    'main/compare_records.html',
                    form=form,
                    groups=groups,
                    selected_group=selected_group,
                    group_snapshots=group_snapshots,
                    snapshot=snapshot,
                    current_predictions=current_predictions,
                    comparison_data=comparison_data,
                    project_name=project_name
                )

            selected_group = request.form.get('group_id')
            snapshot_id = request.form.get('snapshot_id')

            print(f"[DEBUG] Selected group ID: {selected_group}")
            print(f"[DEBUG] Project ID: {project_id}")

            if selected_group:
                group = mongo.db.groups.find_one({'GroupID': selected_group, 'ProjectID': project_id})
                if not group:
                    flash('Group not found', 'warning')
                    return render_template(
                        'main/compare_records.html',
                        form=form,
                        groups=groups,
                        selected_group=selected_group,
                        group_snapshots=group_snapshots,
                        snapshot=snapshot,
                        current_predictions=current_predictions,
                        comparison_data=comparison_data,
                        project_name=project_name
                    )

                print(f"[DEBUG] Group members: {group['members']}")

                query_filter = {
                    'GroupID': selected_group,
                    'ProjectID': project_id
                }
                group_snapshots = list(mongo.db.snapshots.find(query_filter).sort('timestamp', -1))
                print(f"[DEBUG] Found {len(group_snapshots)} snapshots: {[s['name'] for s in group_snapshots]}")

                if not group_snapshots:
                    flash('No snapshots found for this group', 'warning')

                # Generate current predictions for group members
                missing_students = []
                for gitlab_key in group['members']:
                    print(f"[DEBUG] Querying student_metrics for gitlab_key: {gitlab_key}, ProjectID: {project_id}")
                    student = mongo.db.student_metrics.find_one({
                        'gitlab_key': gitlab_key,
                        'ProjectID': project_id
                    })
                    print(f"[DEBUG] Student data for {gitlab_key}: {student}")
                    if student:
                        input_data = [[
                            student.get('num_commits', 0),
                            student.get('total_lines_added', 0),
                            student.get('total_lines_deleted', 0),
                            student.get('total_lines_changed', 0),
                            student.get('num_merge_requests', 0),
                            student.get('num_open_mrs', 0),
                            student.get('num_issues', 0),
                            student.get('num_open_issues', 0)
                        ]]
                        print(f"[DEBUG] Input data for {gitlab_key}: {input_data}")
                        try:
                            prediction = predict_student_performance(input_data, scaler)
                            current_predictions.append({
                                'gitlab_key': gitlab_key,
                                'display_username': student.get('display_username', gitlab_key),
                                'predicted_grade': round(prediction['Predicted Final Grade'], 2)
                            })
                        except Exception as e:
                            print(f"[DEBUG] Prediction error for student {gitlab_key}: {str(e)}")
                            missing_students.append(gitlab_key)
                    else:
                        missing_students.append(gitlab_key)
                print(f"[DEBUG] Generated {len(current_predictions)} current predictions: {current_predictions}")
                if missing_students:
                    flash(f"No metrics found for students: {', '.join(missing_students)}", 'warning')
                if not current_predictions:
                    flash('No current predictions generated. Check student metrics data.', 'warning')

                if snapshot_id:
                    snapshot = mongo.db.snapshots.find_one({'SnapshotID': snapshot_id})
                    if snapshot:
                        comparison_data = {
                            'snapshot': {
                                'name': snapshot['name'],
                                'date': snapshot['timestamp'],
                                'metrics': snapshot['metrics']
                            },
                            'current': {
                                'name': 'Current Predictions',
                                'date': datetime.utcnow(),
                                'metrics': current_predictions
                            }
                        }
                        print(f"[DEBUG] Comparison data: {comparison_data}")
                        flash('Snapshot and current predictions loaded successfully', 'success')
                    else:
                        flash('Snapshot not found', 'error')

        return render_template(
            'main/compare_records.html',
            form=form,
            groups=groups,
            selected_group=selected_group,
            group_snapshots=group_snapshots,
            snapshot=snapshot,
            current_predictions=current_predictions,
            comparison_data=comparison_data,
            project_name=project_name,
            setup_gitlab_url=setup_gitlab_url
        )

    except Exception as e:
        print(f"[DEBUG] Compare records error: {str(e)}")
        flash(f'Error: {str(e)}', 'error')
        return render_template(
            'main/compare_records.html',
            form=form,
            groups=[],
            selected_group=None,
            group_snapshots=[],
            snapshot=None,
            current_predictions=[],
            comparison_data=None,
            project_name='Error Loading Project'
        )
