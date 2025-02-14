import os
import csv
import subprocess
import stat
import time
import datetime
from github import Github
from github import Auth
from github.GithubException import GithubException
import argparse
import logging

# Configuration
GHES_TOKEN = "your_ghes_access_token"
GHEC_TOKEN = "your_ghec_access_token"
GHES_URL = "https://api.github.com"
GHEC_URL = "https://github.com"
TEMP_DIR = "temp_wiki_migration"
SOURCE_ORG = "source_org"  # Replace with your GHES organization name
TARGET_ORG = "target_org"  # Replace with your GHEC organization name

def load_repositories_from_file(repo_file_path):
    repos = []
    try:
        with open(repo_file_path, "r", encoding='utf-8-sig') as file:
            for line in file:
                source_repo, target_repo, topics = line.strip().split(INPUT_FILE_DELIMITER)
                repos.append((source_repo, target_repo))
    except Exception as e:
        log_and_print(f"Error reading the file {repo_file_path}: {e}","error")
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
        logging.error(f": {message}")
        print(f"{RED}{log_datetime}: {message} {RESET}") # Print the message to the console with the formatted datetime & color 
    elif log_level == 'success':
        logging.info(f": {message}")  
        print(f"{GREEN}{log_datetime}: {message} {RESET}") # Print the message to the console with the formatted datetime & color
    else:
        logging.info(f": {message}")
        print(f"{log_datetime}: {message}") # Print the message to the console with the formatted datetime
   

def fetch_repos_from_ghes():
    """Fetch all repositories from the GHES organization."""
    ghes = Github(GHES_TOKEN, base_url=f"{GHES_URL}")
    source_org = ghes.get_organization(SOURCE_ORG)
    return [repo.full_name for repo in source_org.get_repos()]

def clone_and_push_wiki(source_repo, target_repo):
    """Clone wiki from source and push to the target."""
    try:
        # Clone the wiki from GHES
        source_wiki_url = f"{GHES_URL}/{source_repo}.wiki.git"
        target_wiki_url = f"{GHEC_URL}/{target_repo}.wiki.git"
        local_clone_path = os.path.join(TEMP_DIR, source_repo.replace("/", "_") + "_wiki")
        
        clone_cmd = f"git clone https://{GHES_TOKEN}@{source_wiki_url} {local_clone_path}"
        subprocess.run(clone_cmd, shell=True, check=True)
        
        # Push to GHEC
        os.chdir(local_clone_path)
        subprocess.run(f"git remote add ghec https://{GHEC_TOKEN}@{target_wiki_url}", shell=True, check=True)
        subprocess.run("git push ghec main", shell=True, check=True)
        
        print(f"Successfully migrated wiki for {source_repo} to {target_repo}")
    except subprocess.CalledProcessError as e:
        print(f"Error during migration for {source_repo}: {e}")
    finally:
        # Clean up
        os.chdir("../../")
        if os.path.exists(local_clone_path):
            subprocess.run(f"rm -rf {local_clone_path}", shell=True)

def main():
    """Main function to manage wiki migration."""
    # Setup argument parser for command-line flags
    parser = argparse.ArgumentParser(description=f"...Process POST migration validation for repositories...")
    parser.add_argument('-r', '--repo_file',type=str,required=True,help="Path to the CSV file containing list of repositories")
    parser.add_argument('-o', '--output_folder',type=str, default='./output', help="Path to the folder where the migration summary will be saved (default: './output').")
    parser.add_argument('-st', '--source_token_env', type=str, required=True, help="Environment variable name for Source GitHub personal access token")
    parser.add_argument('-dt', '--target_token_env', type=str, required=True, help="Environment variable name for Destination GitHub personal access token")
    parser.add_argument('-sc', '--source_cert_path', type=str, help="Path/location with filename of the Source GHES Certificate  ")
    parser.add_argument('-tc', '--target_cert_path', type=str, help="Path/location with filename of the Target GHEC Certificate ")
    args = parser.parse_args()
    # Get the migration input filename from the argument
    INPUT_FILE_PATH = args.repo_file
    output_log_folder = args.output_folder
    # Extract the base filename without the extension
    base_filename = os.path.splitext(os.path.basename(INPUT_FILE_PATH))[0]

    # Log file name 
    migration_log_file = f"{output_log_folder}/LOG_Desc_{base_filename}_{current_datetime}.log"
    # Extract the directory part of the path
    log_directory = os.path.dirname(migration_log_file)
    # Check if the directory exists, and if not, create it
    if not os.path.exists(log_directory):
        os.makedirs(log_directory)
    # Set up the logger
    logging.basicConfig(filename=f"{migration_log_file}",level=logging.INFO,format='%(asctime)s - %(levelname)s - %(message)s')
    log_and_print(f"...Migration repositories input file path = {INPUT_FILE_PATH}")

    if not os.path.exists(TEMP_DIR):
        os.makedirs(TEMP_DIR)
    
    # Read repository mappings from the CSV file
    repo_mappings = load_repositories_from_file(INPUT_FILE_PATH)
    for repo_name in repo_mappings:
        source_repo = repo_name
        target_repo = repo_name.replace(SOURCE_ORG, TARGET_ORG, 1)  # Map source org to target org
        print(f"Starting migration for {source_repo} to {target_repo}")
        clone_and_push_wiki(source_repo, target_repo)
    
    # Cleanup
    if os.path.exists(TEMP_DIR):
        subprocess.run(f"rm -rf {TEMP_DIR}", shell=True)
    print("Migration completed.")

if __name__ == "__main__":
        ### Source GH Base GitHub URL
    GH_SOURCE_BASE_URL = "https://github.sys.source.com/"
    GH_SOURCE_BASE_API_URL = f"{GH_SOURCE_BASE_URL}/api/v3"
    ### Target GH Base GitHub URL
    GH_TARGET_BASE_API_URL = "https://api.github.com"

    ### repository input file delimiter 
    INPUT_FILE_DELIMITER = "::"

    ### Get the current date and time, and format it
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')
    main()