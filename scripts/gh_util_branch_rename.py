import os
import datetime
from github import Github
from github import Auth
import argparse
import logging
from github.GithubException import GithubException
import requests

# Get source & target repositiroes from comma separated file , 
# <1 source repo> , <2 target repo> , <topic anme>   
def load_repositories_from_file(repo_file_path):
    repos = []  # List to store repo details as strings
    try:
        with open(repo_file_path, "r") as file:
            for line_number, line in enumerate(file, start=1):
                line = line.strip()  # Remove leading/trailing whitespaces
                if not line:
                    continue  # Skip empty lines
                
                # Store the source repo (assuming each line contains only the source repo)
                source_repo = line.strip()  # Just take the full line as the repo name
                
                repos.append(source_repo)
                print(f"Loaded source repo: {source_repo}")  # For debugging, remove after confirming
    except Exception as e:
        log_and_print(f"Error loading repositories from file: {e}")
    
    return repos

#  write to log file & same time print in console 
def log_and_print(message, log_level='info'):
    RED = '\033[31m'
    GREEN = '\033[32m'
    RESET = '\033[0m'
    # Get the current datetime with seconds
    log_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M%S')
    # Log the message to the file based on the log level
    if log_level == 'error':
        # logging.error(f": {message}")
        print(f"{RED}{log_datetime}: {message} {RESET}") # Print the message to the console with the formatted datetime & color 
    elif log_level == 'success':
        # logging.info(f":{message}")  
        print(f"{GREEN}{log_datetime}: {message} {RESET}") # Print the message to the console with the formatted datetime & color
    else:
        # logging.info(f": {message}")
        print(f"{log_datetime}: {message}") # Print the message to the console with the formatted datetime

# Rename a branch in multiple GitHub repositories.
from github import Github, GithubException

def rename_branch_in_repos(g_target, repo_string, old_branch_name, new_branch_name):
    try:
        # Extract the organization and repository name from the input string
        org_name, repo_name = repo_string.split('/')
        log_and_print(f"Processing organization name: {org_name} --- repository: {repo_name}")
        # Get the repository object from GitHub
        repo = g_target.get_organization(org_name).get_repo(repo_name)
 

        # Check if the old branch exists
        branches = [branch.name for branch in repo.get_branches()]
        
        if old_branch_name not in branches:
            log_and_print(f"Branch '{old_branch_name}' does not exist in {repo_name}.","error")
        else:
            # Get the reference (commit) of the old branch
            old_branch_ref = repo.get_git_ref(f"heads/{old_branch_name}")

            # Create a new branch with the new name pointing to the same commit as the old branch
            repo.create_git_ref(ref=f"refs/heads/{new_branch_name}", sha=old_branch_ref.object.sha)
            log_and_print(f"Branch '{old_branch_name}' has been renamed to '{new_branch_name}' in {repo_name}")

            # Optional: Delete the old branch (be careful with this)
            # repo.get_git_ref(f"heads/{old_branch_name}").delete()
            # log_and_print(f"Branch '{old_branch_name}' has been deleted in {repo_name}.")

    except GithubException as e:
        log_and_print(f"An error occurred with repository {repo_name}: {e}","error")

# Rename a GitHub branch using the GitHub API with explicit certificate validation.
def rename_github_branch_with_cert_validation( repo_name, old_branch_name, new_branch_name, token, cert_path):
    api_url = f"https://api.github.com/repos/{repo_name}/branches/{old_branch_name}/rename"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }
    payload = {
        "new_name": new_branch_name
    }
    
    try:
        response = requests.post(api_url, headers=headers, json=payload, verify=cert_path)
        log_and_print(f" ------ response ==={response }")
        if response.status_code == 200:
            log_and_print(f"Branch renamed successfully: {old_branch_name} -> {new_branch_name}","success")
        else:
            log_and_print(f"Failed to rename branch: {response.status_code}","error")
            log_and_print(response.json())
    except requests.exceptions.SSLError as e:
        log_and_print(f"SSL certificate validation failed: {e}","error")
    except Exception as e:
        log_and_print(f"An error occurred: {e}","error")



def main():
    # Setup argument parser for command-line flags
    parser = argparse.ArgumentParser(description=f"...Process POST migration validation for repositories...")
    parser.add_argument('-r', '--repo_file',type=str,required=True,help="Path to the CSV file containing list of repositories")
    
    args = parser.parse_args()

    # Get the current date and time, and format it
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')

    GITHUB_BASE_API_URL = "https://api.github.com"
    # GitHub connection for target repository
    ZILVERTON_GITHUB_TOKEN = os.getenv('ZILVERTON_GITHUB_TOKEN')
    ZILVERTON_CERT_PATH = "C:/00_Projects/CERTs/ZscalerRootCA.crt"
    if not ZILVERTON_GITHUB_TOKEN:
        raise ValueError("ZILVERTON_GITHUB_TOKEN environment variable not set.")
    g_target = Github(base_url=GITHUB_BASE_API_URL, auth=Auth.Token(ZILVERTON_GITHUB_TOKEN), verify=ZILVERTON_CERT_PATH)


    # Get the input path of the filename from the argument - Input file containing repo names
    list_repos_file_path = args.repo_file 
    
    # Extract the base filename without the extension
    base_filename = os.path.splitext(os.path.basename(list_repos_file_path))[0]
    # migration summary details file 
    migration_summary_file_path = f"./output/RENAME_STATUS_{base_filename}_{current_datetime}.csv"
    # Log file name 
    migration_log_file = f"./output/LOG_{base_filename}_{current_datetime}.log"
    # Set up the logger
    logging.basicConfig(filename=f"{migration_log_file}",level=logging.INFO,format='%(asctime)s - %(levelname)s - %(message)s')
    log_and_print(f" Input details file path = {list_repos_file_path}")

    repos_input_details = load_repositories_from_file(list_repos_file_path)

    # Specify the old and new branch names
    old_branch_name = 'master'
    new_branch_name = 'main'

    if not repos_input_details:
        log_and_print(f"No repositories found in the file {list_repos_file_path}.","error")
    else:
        log_and_print(f"...Renaming the Branch '{old_branch_name}' to '{new_branch_name}' Start...")
        for index, repo_detail in enumerate(repos_input_details, start=1):  
            try:
                log_and_print(f"{index}... Renaming the branch at Repo : '{repo_detail}' ")
                # rename_branch_in_repos(g_target, repo_detail, old_branch_name, new_branch_name)
                # Optionally, API method 
                rename_github_branch_with_cert_validation(repo_detail, old_branch_name, new_branch_name, ZILVERTON_GITHUB_TOKEN, ZILVERTON_CERT_PATH)
                log_and_print(f"{index}... Completed Renaming the branch at Repo : '{repo_detail}' ")
            except Exception as e:
                log_and_print(f"{index}... Failed to rename branch at Repo : '{repo_detail}' due to error: {str(e)}")

    log_and_print("*** Migration Process Completed... Review Status & log file... ***")

if __name__ == '__main__':
    main()

    