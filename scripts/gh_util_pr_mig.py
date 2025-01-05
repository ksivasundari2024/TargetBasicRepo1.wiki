import requests
from github import Github
from github.GithubException import GithubException
import json

# Configuration
source_repo = "zilvertonz/usmg-capgemini-migration-utilities"  # Replace with your source repo
target_repo = "zilvertonz/TEST-capgemini-migration-DELETE"  # Replace with your target repo
ghes_url = "https://github.sys.cigna.com/api/v3"  # Replace with your GHES API URL
ghec_url = "https://api.github.com"  # GitHub Cloud API URL
ghes_token = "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"  # Replace with your GHES token
ghec_token = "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"  # Replace with your GHEC token

# Path to your custom CA certificate file (if any)
ghes_ca_cert_path = "C:/00_Projects/CERTs/CignaA1RootCA.crt"  # Custom CA cert for GHES
ghec_ca_cert_path = "C:/00_Projects/CERTs/ZscalerRootCA.crt"  # Custom CA cert for GHEC (optional)

# Create a GitHub client with certificate validation
def create_github_client(token, base_url, cert_path=None):
    """Create a GitHub client for either GHES or GHEC with certificate validation."""
    # Instantiate a regular Github client
    github_client = Github(token, base_url=base_url, verify=cert_path)
    return github_client

def get_open_prs(github_client, repo):
    """Fetch all open PRs from the given repository using PyGithub."""
    try:
        repo_obj = github_client.get_repo(repo)
        open_prs = repo_obj.get_pulls(state='open')
        return open_prs
    except GithubException as e:
        print(f"Error fetching PRs from {repo}: {e}")
        return []

def check_if_pr_exists(github_client, target_repo, head, base):
    """Check if a PR already exists in the target repository."""
    try:
        repo_obj = github_client.get_repo(target_repo)
        # Search for PRs with the same head and base branch
        existing_prs = repo_obj.get_pulls(state='open', head=head, base=base)
        for pr in existing_prs:
            if pr.head.ref == head and pr.base.ref == base:
                print(f"PR from {head} to {base} already exists: #{pr.number}")
                return pr  # Return the existing PR if found
        return None
    except GithubException as e:
        print(f"Error checking for existing PR in {target_repo}: {e}")
        return None

def create_pr(github_client, target_repo, pr_data):
    """Create a new PR in the target repository using PyGithub."""
    try:
        # First, check if the PR already exists
        existing_pr = check_if_pr_exists(github_client, target_repo, pr_data.head.ref, pr_data.base.ref)
        if existing_pr:
            print(f"Skipping PR migration for #{pr_data.number}, it already exists in the target repo.")
            return

        # If no existing PR, create a new one
        repo_obj = github_client.get_repo(target_repo)
        pr = repo_obj.create_pull(
            title=pr_data.title,
            body=pr_data.body,
            head=pr_data.head.ref,  # Branch name
            base=pr_data.base.ref   # Target branch
        )
        print(f"PR migrated successfully to #{pr.number} in the target repo.")
    except GithubException as e:
        print(f"Failed to create PR: {e}")

def migrate_prs(source_repo, target_repo, ghes_url, ghec_url, ghes_token, ghec_token, ghes_cert_path, ghec_cert_path):
    """Migrate open PRs from source_repo to target_repo."""
    print(f"Migrate open PRs from source_repo to target_repo.")
    # Create GitHub clients for both GHES and GHEC with certificate validation
    ghes_client = create_github_client(ghes_token, ghes_url, cert_path=ghes_cert_path)
    ghec_client = create_github_client(ghec_token, ghec_url, cert_path=ghec_cert_path)

    # Get open PRs from source repository (GHES)
    open_prs = get_open_prs(ghes_client, source_repo)
    print(f" open_prs = {open_prs}")
    for pr in open_prs:
        try:
            print(f"Migrating PR #{pr.number}: {pr.title}")
            create_pr(ghec_client, target_repo, pr)
        except Exception as e:
            print(f"Failed to migrate PR #{pr.number}: {e}")

if __name__ == "__main__":
    migrate_prs(source_repo, target_repo, ghes_url, ghec_url, ghes_token, ghec_token, ghes_ca_cert_path, ghec_ca_cert_path)
