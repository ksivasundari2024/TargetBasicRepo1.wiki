import os
import datetime
import argparse
import logging
import requests

# Repository input file delimiter 
INPUT_FILE_DELIMITER = ";"  

# GitHub API base URL 
GITHUB_BASE_API_URL = "https://api.github.com"

# Load repositories and team-role mappings from a file
def load_repositories_from_file(repo_file_path):
    repos = []
    try:
        with open(repo_file_path, "r", encoding='utf-8-sig') as file:
            for line in file:
                repo_detail, github_team_role = line.strip().split(INPUT_FILE_DELIMITER)
                repos.append((repo_detail, github_team_role))
    except Exception as e:
        log_and_print(f"Error reading the file {repo_file_path}: {e}", "error")
    return repos

# Extract repo name & org name from repo string format 'org_name/repo_name'  
def extract_org_and_repo(repo_str: str):
    # Split the string into org and repo name
    org_name, repo_name = repo_str.split('/')
    return org_name, repo_name 

# Log and print messages with colors
def log_and_print(message, log_level='info'):
    RED = '\033[31m'
    GREEN = '\033[32m'
    ORANGE = '\033[38;5;214m' 
    RESET = '\033[0m'
    log_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M%S')
    
    if log_level == 'error':
        logging.error(f": {message}")
        print(f"{RED}{log_datetime}: {message} {RESET}") 
    elif log_level == 'success':
        logging.info(f":{message}")  
        print(f"{GREEN}{log_datetime}: {message} {RESET}") 
    elif log_level == 'warning':
        logging.warning(f":{message}")  
        print(f"{ORANGE}{log_datetime}: {message} {RESET}") 
    else:
        logging.info(f": {message}")
        print(f"{log_datetime}: {message}") 

# Centralized API request function with rate-limit handling
def make_api_request(url, method="GET", headers=None, data=None, verify=True):
    try:
        if method == "GET":
            response = requests.get(url, headers=headers, verify=verify)
        elif method == "PUT":
            response = requests.put(url, headers=headers, json=data, verify=verify)
        else:
            raise ValueError("Unsupported HTTP method")

        # Handle rate limiting
        if response.status_code == 403 and "X-RateLimit-Remaining" in response.headers and response.headers["X-RateLimit-Remaining"] == "0":
            reset_time = int(response.headers.get("X-RateLimit-Reset", 0))
            sleep_time = max(0, reset_time - int(datetime.datetime.now().timestamp()))
            log_and_print(f"Rate limit exceeded. Sleeping for {sleep_time} seconds...", "warning")
            time.sleep(sleep_time)
            return make_api_request(url, method, headers, data, verify)  # Retry after sleep

        response.raise_for_status()
        return response
    except requests.exceptions.RequestException as e:
        log_and_print(f"API request error: {e}", "error")
        raise

# Check and add GitHub team role
def check_and_add_github_team_with_role(org_name, repo_name, team_name, role, token, cert_path):
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }

    try:
        # Step 1: Fetch all teams in the organization
        teams_url = f"{GITHUB_BASE_API_URL}/orgs/{org_name}/teams"
        log_and_print(f"Fetching teams from URL: {teams_url}")
        teams = []
        while teams_url:
            response = make_api_request(teams_url, headers=headers, verify=cert_path)
            teams.extend(response.json())
            teams_url = response.links.get('next', {}).get('url')

        print(" -----------------------------------------------------------Team ---------------------------------------------")
  
        # Find the team slug
        team_slug = next((team['slug'] for team in teams if team['name'] == team_name), None)
        if not team_slug:
            log_and_print(f"ERROR: Team '{team_name}' does not exist in the organization.", "error")
            return

        # Step 2: Check current role on the repository
        res_code = ''
        try:
            repo_team_url = f"{GITHUB_BASE_API_URL}/orgs/{org_name}/teams/{team_slug}/repos/{org_name}/{repo_name}"
            response = make_api_request(repo_team_url, headers=headers, verify=cert_path)
        except Exception as e:
            log_and_print(f"WARNING : Team '{team_name}' is not associated with repository '{repo_name}'. Adding now.{response.status_code} ", "warning")  
            res_code = response.status_code  

        print(f" test {res_code}")
        if res_code == 404:
            log_and_print(f"INFO: Team '{team_name}' is not associated with repository '{repo_name}'. Adding now.", "warning")
        elif res_code == 200 and response.json().get("permission") == role:
            log_and_print(f"INFO: Team '{team_name}' already has the '{role}' role on repository '{repo_name}'.", "success")
            return

        # Step 3: Add or update the team role on the repository
        add_team_url = f"{GITHUB_BASE_API_URL}/orgs/{org_name}/teams/{team_slug}/repos/{org_name}/{repo_name}"
        payload = {"permission": role}
        make_api_request(add_team_url, method="PUT", headers=headers, data=payload, verify=cert_path)
        log_and_print(f"SUCCESS: Assigned '{role}' role to team '{team_name}' on repository '{repo_name}'.", "success")

    except Exception as e:
        log_and_print(f"ERROR: An unexpected error occurred: {e}", "error")


# Main function
def main():
    parser = argparse.ArgumentParser(description="Add GitHub teams with roles to repositories.")
    parser.add_argument('-r', '--repo_file', type=str, required=True, help="Path to the CSV file containing list of repositories")
    parser.add_argument('-o', '--output_folder', type=str, default='./output', help="Path to the folder where the migration summary will be saved (default: './output').")
    args = parser.parse_args()

    list_repos_file_path = args.repo_file
    output_log_folder = args.output_folder

    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')

    TARGET_GITHUB_TOKEN = os.getenv('ZILVERTON_GITHUB_TOKEN')
    TARGET_CERT_PATH = os.getenv('ZILVERTON_CERT_PATH')

    if not TARGET_GITHUB_TOKEN:
        raise ValueError("ZILVERTON_GITHUB_TOKEN environment variable not set.")
    if not TARGET_CERT_PATH:
        raise ValueError("ZILVERTON_CERT_PATH environment variable not set.")


    branch_util_summary_file = f"{output_log_folder}/Add_Team_STATUS_{current_datetime}.csv"
    migration_log_file = f"{output_log_folder}/LOG_{current_datetime}.log"

    os.makedirs(output_log_folder, exist_ok=True)
    logging.basicConfig(filename=migration_log_file, level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

    repos_input_details = load_repositories_from_file(list_repos_file_path)

    if not repos_input_details:
        log_and_print(f"No repositories found in the file {list_repos_file_path}.", "error")
    else:
        for index, (repo_detail, github_team_mapping) in enumerate(repos_input_details, start=1):
            try:
                log_and_print(f"{index}: Processing repository '{repo_detail}' with team mappings '{github_team_mapping}'.")
                github_team_role_list = github_team_mapping.split(",")

                # extract org and repo from input data 
                org_name, repo_name = extract_org_and_repo(repo_detail)

                for mapping in github_team_role_list:
                    team_name, role_name = mapping.split("=")
                    check_and_add_github_team_with_role(
                        org_name,
                        repo_name,
                        team_name,
                        role=role_name,
                        token=TARGET_GITHUB_TOKEN,
                        cert_path=TARGET_CERT_PATH
                    )

            except Exception as e:
                log_and_print(f"Failed to process repository '{repo_detail}' due to error: {str(e)}", "error")

    log_and_print("********* Process Completed. Review log files for details. *********")

if __name__ == '__main__':
    main()
