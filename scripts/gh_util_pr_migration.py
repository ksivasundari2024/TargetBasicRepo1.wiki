import requests
import json

# Configuration
source_repo = "zilvertonz/usmg-capgemini-migration-utilities"  # Replace with your source repo
target_repo = "zilvertonz/TEST-capgemini-migration-DELETE"  # Replace with your target repo
ghes_url = "https://api.github.com" #"https://github.sys.cigna.com/api/v3"  # Replace with your GHES API URL
ghec_url = "https://api.github.com"  # GitHub Cloud API URL
ghes_token = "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" # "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"  # Replace with your GHES token
ghec_token = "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"  # Replace with your GHEC token

# Path to your custom CA certificate file (if any)
ghes_ca_cert_path = "C:/00_Projects/CERTs/ZscalerRootCA.crt"  #"C:/00_Projects/CERTs/CignaA1RootCA.crt"  # Custom CA cert for GHES
ghec_ca_cert_path = "C:/00_Projects/CERTs/ZscalerRootCA.crt"  # Custom CA cert for GHEC (optional)

# Headers for API requests
ghes_headers = {"Authorization": f"token {ghes_token}"}
ghec_headers = {"Authorization": f"token {ghec_token}"}

def get_open_prs(repo, base_url, headers, cert_path=None):
    """Fetch all open PRs from the given repository."""
    url = f"{base_url}/repos/{repo}/pulls?state=open"
    response = requests.get(url, headers=headers, verify=cert_path)
    response.raise_for_status()
    return response.json()

def create_pr(target_repo, base_url, headers, pr_data, cert_path=None):
    """Create a new PR in the target repository."""
    url = f"{base_url}/repos/{target_repo}/pulls"
    payload = {
        "title": pr_data["title"],
        "head": pr_data["head"]["ref"],  # Branch name
        "base": pr_data["base"]["ref"],  # Target branch
        "body": pr_data["body"]
    }
    response = requests.post(url, headers=headers, json=payload, verify=cert_path)
    response.raise_for_status()
    return response.json()

def migrate_prs(source_repo, target_repo, ghes_url, ghec_url, ghes_headers, ghec_headers, ghes_cert_path, ghec_cert_path):
    """Migrate open PRs from source_repo to target_repo."""
    print(" Migrate open PRs from source_repo to target_repo.")
    open_prs = get_open_prs(source_repo, ghes_url, ghes_headers, cert_path=ghes_cert_path)
    print(f" opne PRs of {source_repo} = {open_prs}")
    for pr in open_prs:
        try:
            print(f"Migrating PR #{pr['number']}: '{pr['title']}'")
            new_pr = create_pr(target_repo, ghec_url, ghec_headers, pr, cert_path=ghec_cert_path)
            print(f"PR migrated successfully to #{new_pr['number']} in the target repo.")
        except Exception as e:
            print(f"Failed to migrate PR #{pr['number']}: {e}")

if __name__ == "__main__":
    migrate_prs(source_repo, target_repo, ghes_url, ghec_url, ghes_headers, ghec_headers, ghes_ca_cert_path, ghec_ca_cert_path)
