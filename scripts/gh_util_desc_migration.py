import os
import datetime
from github import Github
from github import Auth
import argparse
import logging
from github.GithubException import GithubException
import requests
import csv 

def load_repositories_from_file(repo_file_path):
    repos = []
    try:
        with open(repo_file_path, "r", encoding='utf-8-sig') as file:
            for line in file:
                # Split line and take only the first two elements (source and target repos)
                parts = line.strip().split(INPUT_FILE_DELIMITER)
                if len(parts) >= 2:
                    source_repo, target_repo = parts[0], parts[1]
                    repos.append((source_repo, target_repo))
    except Exception as e:
        log_and_print(f"Error reading the file {repo_file_path}: {e}","error")
    return repos

# Migrate descriptions from source and destination github rep 
def migrate_repository_descriptions(source_repo, target_repo, gh_source, gh_destination_obj):
    log_and_print(f"...Description migration from source repo '{source_repo}' to target repo '{target_repo}' ")
    # Get the current date and time
    current_migrated_datetime = datetime.datetime.now().strftime('%m-%d-%Y')
    s_description = ""
    
    try:
        try:
            # Fetch source repository
            repo_obj = gh_source.get_repo(source_repo)
            s_description = repo_obj.description or " "
            log_and_print(f"...Source Repo description ['{s_description}']")
        except Exception as ee:
            log_and_print(f"...Error while getting Description : {ee} ","error")
            return
            
        # Fetch destination repository
        dest_repo = gh_destination_obj.get_repo(target_repo)
        
        # Check if destination already has a migration date
        existing_desc = dest_repo.description or ""
        if "(Date Migrated:" in existing_desc:
            # Extract the base description (everything before the migration date)
            base_desc = existing_desc.split("(Date Migrated:")[0].strip()
            # Extract existing migration dates
            existing_dates = existing_desc[existing_desc.find("(Date Migrated:"):]
            
            # Check if current date already exists in the migration dates
            if current_migrated_datetime in existing_dates:
                log_and_print(f"...Current date {current_migrated_datetime} already exists in migration dates, skipping append")
                return
                
            # Remove the closing parenthesis for appending
            if existing_dates.endswith(")"):
                existing_dates = existing_dates[:-1]
            # Append new migration date
            t_description = f"{base_desc} {existing_dates}, {current_migrated_datetime})"
        else:
            # If no existing migration date, use source description and add new date
            t_description = f"{s_description} - (Date Migrated: {current_migrated_datetime})"
            
        log_and_print(f"...Target description will be: [{t_description}]")
        # Update the repository description in the destination
        dest_repo.edit(description=t_description)
        log_and_print(f"...Successfully updated description for {target_repo}")
        
    except Exception as e:
        log_and_print(f"...ERROR: Failed to update description for source: {source_repo} -> destination: {target_repo}: Error: [{e}]...","error")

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
   

def main():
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


    # Retrieve GitHub tokens from the specified environment variables
    source_token = os.getenv(args.source_token_env)
    destination_token = os.getenv(args.target_token_env)
    # Retrieve certificate path from the specified environment variables
    SOURCE_CERT_PATH = args.source_cert_path
    TARGET_CERT_PATH = args.target_cert_path
    
    # Initialize PyGitHub clients
    if not SOURCE_CERT_PATH:
        raise ValueError("SOURCE_CERT_PATH environment variable not set.")
    gh_source = Github(base_url=f"{GITHUB_SOURCE_BASE_API_URL}", auth=Auth.Token(source_token), verify=SOURCE_CERT_PATH)

    if not TARGET_CERT_PATH:
        raise ValueError("TARGET_CERT_PATH environment variable not set.")
    gh_target = Github(base_url=f"{GITHUB_TARGET_BASE_API_URL}", auth=Auth.Token(destination_token), verify=TARGET_CERT_PATH)


    # Read repository mappings from the CSV file
    repo_mappings = load_repositories_from_file(INPUT_FILE_PATH)
    if not repo_mappings:
        log_and_print(f"*** No repositories found in the input file {INPUT_FILE_PATH}.","error")
        return

    # Process each pair of source and target repos
    for count, (source_repo_name, target_repo_name) in enumerate(repo_mappings, start=1):
        log_and_print(f"...{count}: Processing '{source_repo_name}' -> '{target_repo_name}'...")
        # Migrate descriptions for the specified repository mappings
        migrate_repository_descriptions(source_repo_name, target_repo_name, gh_source, gh_target)


if __name__ == "__main__":
    GITHUB_SOURCE_BASE_API_URL = "https://api.github.com"  
    GITHUB_TARGET_BASE_API_URL = "https://api.github.com"

    # repository input file delimiter 
    INPUT_FILE_DELIMITER = "::"
    # Get the current date and time, and format it
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')

    main()
