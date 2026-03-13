# GitApp: Student Performance Analytics & Prediction

[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![Flask](https://img.shields.io/badge/flask-v2.0+-green.svg)](https://flask.palletsprojects.com/)
[![MongoDB](https://img.shields.io/badge/mongodb-v5.0+-forestgreen.svg)](https://www.mongodb.com/)

GitApp is a specialized analytics platform designed to track and analyze student productivity within GitLab environments. By integrating directly with the GitLab API and leveraging machine learning, GitApp provides real-time insights into development patterns and predicts student performance metrics.

## 🚀 Key Features

- **Automated GitLab Sync**: Seamlessly fetches commits, issues, and merge requests from specified GitLab projects and groups.
- **ML-Powered Predictions**: Utilizes pre-trained Scikit-learn models to predict student grades and performance levels based on their activity.
- **Data Snapshots**: Captures periodic snapshots of development progress for longitudinal analysis.
- **Analytics Dashboard**: (In-development) Visualizes productivity metrics and predictive outcomes.
- **Multi-Model Support**: Includes specialized models for grade prediction, performance classification (Pass/Fail), and overall student ranking.

## 🛠 Tech Stack

- **Backend**: Python 3.10, Flask
- **Database**: MongoDB (PyMongo)
- **Machine Learning**: Scikit-Learn, Joblib (for `.pkl` model serialization)
- **Frontend**: Jinja2 Templates, HTML/CSS
- **Integrations**: GitLab REST API

## 🏗 Architecture

```mermaid
graph TD
    A[GitLab API] -->|Fetch Data| B(GitApp Backend)
    B -->|Store/Retrieve| C[(MongoDB)]
    B -->|Load Models| D[ML Prediction Engine]
    D -->|Predict Grades| E(User Dashboard)
    B -->|Render| E
```

## 📋 Prerequisites

- Python 3.10+
- MongoDB instance (Atlas or local)
- GitLab Personal Access Token

## ⚙️ Installation & Setup

1. **Clone the repository**:
   ```bash
   git clone https://github.com/your-username/pecd2025-pl3g1.git
   cd pecd2025-pl3g1/GitApp
   ```

2. **Create and activate a virtual environment**:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

4. **Environment Configuration**:
   Create a `.env` file in the `GitApp/` directory (use `.env.example` as a template):
   ```env
   SECRET_KEY=your_secret_key
   MONGO_URI=mongodb+srv://...
   GITLAB_TOKEN=your_token
   ```

5. **Run the application**:
   ```bash
   python run.py
   ```
   The app will be available at `http://localhost:5000`.

## 📂 Project Structure

- `GitApp/run.py`: Application entry point.
- `GitApp/my_app/`: Core application logic (Blueprints, Models, Views).
- `GitApp/models/`: Directory containing pre-trained `.pkl` ML models.
- `GitApp/Gitlab_Fetching/`: Logic for interacting with the GitLab API.
- `requirements.txt`: Project dependencies for reproducibility.

## 📄 License

[MIT](https://choosealicense.com/licenses/mit/)
