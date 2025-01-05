import requests
from github import Github

# Personal Access Tokens
SOURCE_TOKEN = "???"   # nanjansudhakar
DESTINATION_TOKEN = "???"  # sense.ops.paradigm 

# API URLs for REST requests
GHES_API_URL = "https://api.github.com"  # "https://<ghes-instance-url>/api/v3"
GHEC_API_URL = "https://api.github.com"

# Headers for REST requests
GHES_HEADERS = {"Authorization": f"token {SOURCE_TOKEN}"}
GHEC_HEADERS = {"Authorization": f"token {DESTINATION_TOKEN}"}

# Initialize PyGitHub clients
source_client = Github(SOURCE_TOKEN)
destination_client = Github(DESTINATION_TOKEN)


def get_gists_rest(api_url, headers):
    """Fetch Gists using the REST API."""
    gists = []
    url = f"{api_url}/gists"
    while url:
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        gists.extend(response.json())
        # Handle pagination
        url = response.links.get("next", {}).get("url")
    return gists


def get_gists_pygithub(client):
    """Fetch Gists using PyGitHub."""
    return client.get_user().get_gists()


def create_gist_rest(api_url, headers, gist):
    """Create a Gist using the REST API."""
    files = {}
    for file_name, content in gist["files"].items():
        # Fetch the raw content for each file
        raw_url = content["raw_url"]
        raw_response = requests.get(raw_url, headers=headers)
        raw_response.raise_for_status()
        files[file_name] = {"content": raw_response.text}

    gist_data = {
        "description": gist["description"],
        "public": gist["public"],
        "files": files,
    }

    response = requests.post(f"{api_url}/gists", headers=headers, json=gist_data)
    if response.status_code == 201:
        print(f"Successfully migrated Gist (REST): {gist['id']}")
    else:
        print(f"Failed to migrate Gist (REST): {gist['id']}. Error: {response.status_code} - {response.text}")



def create_gist_pygithub(client, gist):
    """Create a Gist using PyGitHub."""
    files = {file_name: {"content": file.content} for file_name, file in gist.files.items()}
    try:
        client.get_user().create_gist(gist.public, files, gist.description)
        print(f"Successfully migrated Gist (PyGitHub): {gist.id}")
    except Exception as e:
        print(f"Failed to migrate Gist (PyGitHub): {gist.id}. Error: {e}")


def migrate_gists(use_rest=False):
    """
    Migrate Gists from GHES to GHEC.
    Args:
        use_rest (bool): Whether to use REST API instead of PyGitHub.
    """
    # Fetch Gists
    if use_rest:
        source_gists = get_gists_rest(GHES_API_URL, GHES_HEADERS)
    else:
        source_gists = get_gists_pygithub(source_client)

    # Migrate Gists
    for gist in source_gists:
        if use_rest:
            create_gist_rest(GHEC_API_URL, GHEC_HEADERS, gist)
            print(f" rest api ===> source gist = {gist} ")
        else:
            create_gist_pygithub(destination_client, gist)
            print(f" pygithub ===> source gist = {gist} ")


if __name__ == "__main__":
    # Choose the approach: REST API or PyGitHub
    USE_REST_API = True  # Set to True to use REST API, or False to use PyGitHub

    # Migrate Gists from GHES to GHEC
    migrate_gists(use_rest=USE_REST_API)