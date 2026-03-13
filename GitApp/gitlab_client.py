# gitlab_client.py
import gitlab
from config import API_TOKEN, GITLAB_URL


class GitLabClient:
    def __init__(self):
        self.gl = None

    def connect(self):
        self.gl = gitlab.Gitlab(GITLAB_URL, private_token=API_TOKEN)
        self.gl.auth()
        return self.gl

# Global instance to import
gitlab_client = GitLabClient()
