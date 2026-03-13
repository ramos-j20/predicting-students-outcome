import pymongo
from config import DATABASE_NAME, MONGO_URI


class MongoDB:
    def __init__(self):
        self.client = None
        self.db = None

    def init_app(self, app=None):
        # Connect to MongoDB with the provided URI
        self.client = pymongo.MongoClient(MONGO_URI)
        self.db = self.client[DATABASE_NAME]
        
        # collections
        self.merge_requests = self.db["merge_requests"]
        self.issues = self.db["issues"]
        self.commits = self.db["commits"]
        self.student_metrics = self.db["student_metrics"]
        self.users = self.db["users"]
        self.projects = self.db["projects"]
        self.groups = self.db["groups"]
        self.snapshots = self.db["snapshots"]
        self.predictions = self.db["predictions"]

# Global instance to import in the rest of your app
mongo = MongoDB()
