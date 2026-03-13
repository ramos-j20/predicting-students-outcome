import re
from datetime import datetime, timedelta

import pandas as pd
import requests
from config import GITLAB_URL, MONGO_URI
from fuzzywuzzy import fuzz
from gitlab import Gitlab
from pymongo import MongoClient

# MongoDB Configuration
DATABASE_NAME = "pecd_database"
STUDENT_METRICS_COL = "student_metrics"

client = MongoClient(MONGO_URI)
db = client[DATABASE_NAME]


def fetch_gitlab_members_mapping(gitlab_url, project_id, private_token):
    """Fetch project members from GitLab and return a mapping from normalized full name to username."""
    print("\n=== Fetching GitLab Member Mapping ===")
    url = f"{gitlab_url}/api/v4/projects/{project_id}/members/all"
    headers = {"PRIVATE-TOKEN": private_token}
    try:
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        members = response.json()
        mapping = {}
        for member in members:
            # Normalize full name: lowercase and strip extra spaces
            full_name = " ".join(member['name'].split()).lower()
            username = member['username'].strip()
            print(f"Member mapping: Name: {full_name}, Username: {username}")
            mapping[full_name] = username

        # Both "goncalo" and "goncalo cartaxana" will map to "goncalocartaxana"
        mapping["gonçalo"] = "goncalocartaxana"
        mapping["goncalo cartaxana"] = "goncalocartaxana"
        # Map "amine khalfallah" to "BossCat09"
        mapping["amine khalfallah"] = "BossCat9099"

        return mapping
    except requests.exceptions.RequestException as e:
        print(f"Error fetching GitLab members: {e}")
        return {}

def fetch_gitlab_commits(project, since=None):
    """
    Fetch commits from GitLab.
    If 'since' is provided, fetch only commits created on or after that timestamp.
    The merge_key is initially set to author_name.
    """
    print("Fetching commits...")
    if since:
        commits = project.commits.list(all=True, get_all=True, since=since)
    else:
        commits = project.commits.list(all=True, get_all=True)
    commit_list = []
    for commit in commits:
        details = project.commits.get(commit.id)
        author_name = details.author_name or 'unknown'
        merge_key = author_name  # will be updated later using the member mapping
        commit_list.append({
            "commit_id": details.id,
            "author_name": author_name,
            "author_email": details.author_email or None,
            "normalized_username": author_name,
            "merge_key": merge_key,
            "lines_added": details.stats['additions'],
            "lines_deleted": details.stats['deletions'],
            "lines_changed": details.stats['additions'] + details.stats['deletions'],
            "created_at": details.created_at,
        })
    return pd.DataFrame(commit_list)

def fetch_gitlab_issues(project, since=None):
    """
    Fetch issues from GitLab.
    The merge key is based on issue.author['username'].
    """
    print("Fetching issues...")
    if since:
        issues = project.issues.list(all=True, get_all=True, created_after=since)
    else:
        issues = project.issues.list(all=True, get_all=True)
    issue_list = []
    for issue in issues:
        raw_username = issue.author['username']
        merge_key = raw_username
        issue_list.append({
            "issue_id": issue.iid,
            "issue_author_username": raw_username,
            "normalized_username": raw_username,
            "merge_key": merge_key,
            "state": issue.state,
            "updated_at": issue.updated_at
        })
    return pd.DataFrame(issue_list)

def fetch_gitlab_merge_requests(project, since=None):
    """
    Fetch merge requests from GitLab.
    The merge key is based on mr.author['username'].
    """
    print("Fetching merge requests...")
    if since:
        mrs = project.mergerequests.list(all=True, get_all=True, created_after=since)
    else:
        mrs = project.mergerequests.list(all=True, get_all=True)
    mr_list = []
    for mr in mrs:
        raw_username = mr.author['username']
        merge_key = raw_username
        mr_list.append({
            "merge_request_id": mr.iid,
            "mr_author_username": raw_username,
            "normalized_username": raw_username,
            "merge_key": merge_key,
            "state": mr.state,
            "updated_at": mr.updated_at,
        })
    return pd.DataFrame(mr_list)

def clean_and_aggregate(df_group):
    """Group and aggregate data by exact gitlab_key and compute the latest activity."""
    if df_group.empty:
        print("Input DataFrame is empty")
        return pd.DataFrame()

    # Clean and standardize gitlab_key
    df_group['gitlab_key'] = (
        df_group['gitlab_key']
        .astype(str)
        .str.strip()
        .replace({'nan': None, 'None': None, '': None})
        .fillna('Unknown')
    )

    print(f"\nGrouping {len(df_group)} records by exact gitlab_key...")

    timestamp_cols = ['last_activity_commit', 'last_activity_mr', 'last_activity_issue']
    aggregated_data = []
    
    for key, subset in df_group.groupby('gitlab_key'):
        display_names = subset['display_username'].dropna().unique()
        display_username = display_names[0] if len(display_names) > 0 else key

        agg_data = {
            'gitlab_key': key,
            'display_username': display_username,
            'num_commits': subset['num_commits'].sum() if 'num_commits' in subset else 0,
            'num_merge_requests': subset['num_merge_requests'].sum() if 'num_merge_requests' in subset else 0,
            'num_open_mrs': subset['num_open_mrs'].sum() if 'num_open_mrs' in subset else 0,
            'num_issues': subset['num_issues'].sum() if 'num_issues' in subset else 0,
            'num_open_issues': subset['num_open_issues'].sum() if 'num_open_issues' in subset else 0,
            'total_lines_changed': subset['total_lines_changed'].sum() if 'total_lines_changed' in subset else 0,
            'total_lines_deleted': subset['total_lines_deleted'].sum() if 'total_lines_deleted' in subset else 0,
            'total_lines_added': subset['total_lines_added'].sum() if 'total_lines_added' in subset else 0,
        }

        timestamps = []
        for col in timestamp_cols:
            if col in subset.columns:
                subset[col] = pd.to_datetime(subset[col], utc=True)
                print(f"Debug: Timestamps for {col} in group {key}:\n", subset[col].head())
                ts_series = subset[col].dropna()
                if not ts_series.empty:
                    max_ts = ts_series.max()
                    agg_data[col] = max_ts
                    timestamps.append(max_ts)
                else:
                    agg_data[col] = None

        agg_data['last_activity'] = max(timestamps) if timestamps else None
        aggregated_data.append(agg_data)

    result_df = pd.DataFrame(aggregated_data)
    all_timestamp_cols = timestamp_cols + ['last_activity']
    for col in all_timestamp_cols:
        if col in result_df.columns:
            result_df[col] = pd.to_datetime(result_df[col], utc=True)

    print(f"\nAggregated {len(df_group)} records into {len(result_df)} groups")
    return result_df

def process_and_clean_data(commits_df, mr_df, issue_df, member_mapping):
    """Process and merge GitLab data using member mapping.
       Uses the commit's author_name to look up the username and aggregates all data.
    """
    print("\nInput Data Samples:")
    if not commits_df.empty:
        print("\nCommits sample:")
        print(commits_df[['merge_key', 'author_name']].head())
    if not mr_df.empty:
        print("\nMerge Requests sample:")
        print(mr_df[['merge_key', 'mr_author_username']].head())
    if not issue_df.empty:
        print("\nIssues sample:")
        print(issue_df[['merge_key', 'issue_author_username']].head())

    # Update commits: map author_name (normalized) to username using the member mapping.
    if not commits_df.empty and 'author_name' in commits_df.columns:
        commits_df['merge_key'] = commits_df['author_name'].apply(
            lambda name: member_mapping.get(" ".join(name.strip().split()).lower(), name.strip())
        )

    # Merge requests and issues already use username as merge_key.
    # Proceed with aggregation:
    if not commits_df.empty:
        commits_agg = commits_df.groupby('merge_key').agg({
            'commit_id': 'count',
            'lines_added': 'sum',
            'lines_deleted': 'sum',
            'lines_changed': 'sum',
            'created_at': 'max',
            'author_name': 'first'
        }).reset_index().rename(columns={
            'commit_id': 'num_commits',
            'lines_added': 'total_lines_added',
            'lines_deleted': 'total_lines_deleted',
            'lines_changed': 'total_lines_changed',
            'created_at': 'last_activity_commit'
        })
    else:
        commits_agg = pd.DataFrame(columns=[
            'merge_key', 'num_commits', 'author_name',
            'total_lines_added', 'total_lines_deleted', 'total_lines_changed',
            'last_activity_commit'
        ])

    if not mr_df.empty and 'merge_key' in mr_df.columns:
        mr_agg = mr_df.groupby('merge_key').agg({
            'merge_request_id': 'count',
            'state': lambda s: sum(1 for st in s if st == 'opened'),
            'updated_at': 'max',
            'mr_author_username': 'first'
        }).reset_index().rename(columns={
            'merge_request_id': 'num_merge_requests',
            'state': 'num_open_mrs',
            'updated_at': 'last_activity_mr'
        })
    else:
        mr_agg = pd.DataFrame(columns=[
            'merge_key', 'num_merge_requests', 'mr_author_username',
            'num_open_mrs', 'last_activity_mr'
        ])

    if not issue_df.empty and 'merge_key' in issue_df.columns:
        issue_agg = issue_df.groupby('merge_key').agg({
            'issue_id': 'count',
            'state': lambda s: sum(1 for st in s if st == 'opened'),
            'updated_at': 'max',
            'issue_author_username': 'first'
        }).reset_index().rename(columns={
            'issue_id': 'num_issues',
            'state': 'num_open_issues',
            'updated_at': 'last_activity_issue'
        })
    else:
        issue_agg = pd.DataFrame(columns=[
            'merge_key', 'num_issues', 'issue_author_username',
            'num_open_issues', 'last_activity_issue'
        ])

    merged_df = pd.merge(commits_agg, mr_agg, on='merge_key', how='outer')
    merged_df = pd.merge(merged_df, issue_agg, on='merge_key', how='outer')

    for col in ['num_commits', 'total_lines_added', 'total_lines_deleted',
                'total_lines_changed', 'num_merge_requests', 'num_open_mrs',
                'num_issues', 'num_open_issues']:
        if col in merged_df.columns:
            merged_df[col] = merged_df[col].fillna(0)

    # Use only the merge_key (now guaranteed to be the username) for display.
    merged_df['display_username'] = merged_df['merge_key']

    print("\nMerged DataFrame before aggregation:")
    print(merged_df[['merge_key', 'display_username']].head())
    merged_df = merged_df.rename(columns={'merge_key': 'gitlab_key'})

    final_df = clean_and_aggregate(merged_df)
    print("\nFinal DataFrame after processing:")
    print("Columns:", final_df.columns.tolist())
    print("Sample data:\n", final_df[['gitlab_key', 'display_username', 'num_commits',
                     'num_merge_requests', 'num_open_mrs', 'num_issues', 
                     'num_open_issues', 'total_lines_changed', 
                     'total_lines_deleted', 'total_lines_added', 'last_activity']].head())
    return final_df

def upload_to_mongodb(df):
    collection = db[STUDENT_METRICS_COL]
    print(f"\nUpserting {len(df)} records into MongoDB")
    upsert_count = 0

    excluded_fields = ['last_activity_commit', 'last_activity_mr', 'last_activity_issue']

    for _, row in df.iterrows():
        try:
            doc = {}
            for key, value in row.items():
                if key in excluded_fields:
                    continue
                if pd.isna(value):
                    doc[key] = None
                elif isinstance(value, pd.Timestamp):
                    doc[key] = value.tz_localize(None) if value.tz is None else value.tz_convert(None)
                else:
                    doc[key] = value

            if 'ProjectID' not in doc:
                doc['ProjectID'] = None

            filter_query = {
                'gitlab_key': doc['gitlab_key'],
                'ProjectID': doc.get('ProjectID')
            }
            result = collection.update_one(
                filter_query,
                {'$set': doc},
                upsert=True
            )
            if result.upserted_id:
                upsert_count += 1

        except Exception as e:
            print(f"Error upserting record for {row['gitlab_key']}: {str(e)}")
            continue

    print(f"✅ Successfully upserted {upsert_count} records into MongoDB")

def update_gitlab_data(api_token, project_id):
    print("🚀 Starting GitLab data fetching & processing...")
    gl = Gitlab(GITLAB_URL, private_token=api_token)
    project = gl.projects.get(project_id)

    # Fetch the member mapping (name -> username)
    member_mapping = fetch_gitlab_members_mapping(GITLAB_URL, project_id, api_token)

    idstamp_collection = db["IdStamp"]
    existing_stamp = idstamp_collection.find_one({"ProjectID": project_id})
    since = None
    if existing_stamp and existing_stamp.get("Timestamp"):
        last_timestamp = existing_stamp.get("Timestamp")
        print(f"Last fetched timestamp for ProjectID {project_id} was {last_timestamp}")
        since = last_timestamp.isoformat()
    else:
        print(f"No previous timestamp found for ProjectID {project_id}. Fetching all data.")

    commits_df = fetch_gitlab_commits(project)
    mr_df = fetch_gitlab_merge_requests(project)
    issue_df = fetch_gitlab_issues(project)

    if not commits_df.empty: 
        print("Commit merge keys:", commits_df['merge_key'].unique())
    else:
        print("No commits fetched.")
    if not mr_df.empty:
        print("Merge Request merge keys:", mr_df['merge_key'].unique())
    else:
        print("No merge requests fetched.")
    if not issue_df.empty:
        print("Issue merge keys:", issue_df['merge_key'].unique())
    else:
        print("No issues fetched.")

    final_aggregated_df = process_and_clean_data(commits_df, mr_df, issue_df, member_mapping)
    final_aggregated_df['ProjectID'] = project_id

    upload_to_mongodb(final_aggregated_df)

    current_timestamp = datetime.utcnow()
    result = idstamp_collection.update_one(
        {"ProjectID": project_id},
        {"$set": {"Timestamp": current_timestamp}},
        upsert=True
    )
    if result.upserted_id:
        print(f"Inserted new IdStamp record for ProjectID {project_id}")
    else:
        print(f"Updated IdStamp record for ProjectID {project_id} with new timestamp {current_timestamp}")

    print("🎉 Data fetching, cleaning, and uploading complete!")