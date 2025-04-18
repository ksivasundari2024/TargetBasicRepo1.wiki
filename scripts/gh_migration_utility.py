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
import warnings  # Add this import
from urllib3.exceptions import InsecureRequestWarning  # Add this import

# Suppress only the single InsecureRequestWarning from urllib3 needed
warnings.simplefilter('ignore', InsecureRequestWarning)

def print_migration_header(repo_name, phase="Starting Migration", counter=None):
    """Prints a visually distinct header for repository migration steps."""
    # ANSI color codes
    BLUE = '\033[94m'      # Light blue for borders
    CYAN = '\033[96m'      # Cyan for repo name
    YELLOW = '\033[93m'    # Yellow for phase
    MAGENTA = '\033[95m'   # Magenta for counter
    RESET = '\033[0m'      # Reset color
    BOLD = '\033[1m'       # Bold text

    # Current timestamp
    timestamp = datetime.datetime.now().strftime('%H:%M:%S')
    
    # Format the counter if provided
    counter_display = f"{MAGENTA}[{counter}]{RESET}" if counter is not None else ""
    
    # Create the header components
    border = f"{BLUE}{'=' * 40}{RESET}"
    repo_display = f"{CYAN}{BOLD}{repo_name}{RESET}"
    phase_display = f"{YELLOW}{phase}{RESET}"
    
    # Print the formatted header
    print(f"\n{border}")
    print(f"  {counter_display} {phase_display}")
    print(f"  Repository: {repo_display}")
    print(f"  Time: {timestamp}")
    print(f"{border}\n")

def load_repositories_from_file(repo_file_path):
    repos = []
    try:
        with open(repo_file_path, "r", encoding='utf-8-sig') as file:
            for line in file:
                source_repo, target_repo = line.strip().split(INPUT_FILE_DELIMITER)
                repos.append((source_repo, target_repo))
    except Exception as e:
        log_and_print(f"...Error reading the file {repo_file_path}: {e}","error")
    return repos

def load_collaborator_mappings(collab_file_path):
    """Load collaborator mappings from a file with format 'source_username::target_username'."""
    mappings = {}
    try:
        log_and_print(f"...Loading collaborator mappings from {collab_file_path}...")
        with open(collab_file_path, "r", encoding='utf-8-sig') as file:
            for line in file:
                if line.strip():  # Skip empty lines
                    source_user, target_user = line.strip().split(INPUT_FILE_DELIMITER)
                    mappings[source_user] = target_user
        log_and_print(f"...Loaded {len(mappings)} collaborator mappings from {collab_file_path}")
    except Exception as e:
        log_and_print(f"...Error reading collaborator mapping file {collab_file_path}: {e}", "error")
    return mappings

def create_or_update_repo(gh_target, org_repo_name, visibility="private"):
    try:
        log_and_print(f"...Creating Target Repository '{org_repo_name}' ...")
        # repo = gh_target.get_organization(org_name).get_repo(repo_name)
        repo = gh_target.get_repo(f"{org_repo_name}")
        log_and_print(f"...Repository '{org_repo_name}' already exists. Updating...")
        return repo
    except Exception:
        try:
            org_name, repo_name = extract_org_and_repo(org_repo_name)
            log_and_print(f"...Creating repository '{repo_name}' under organization '{org_name}' with visibility '{visibility}'...")
            # Set private flag based on visibility
            is_private = (visibility == "private")
            repo = gh_target.get_organization(org_name).create_repo(repo_name, private=is_private, visibility=visibility) 
            # repo = gh_target.create_repo(f"{org_name}/{repo_name}", private=False, visibility="internal") 
            log_and_print(f"***Repository '{repo.name}' created successfully with visibility '{visibility}'.","success")
            return repo
        except Exception as e:
            log_and_print(f"...Error while creating repository '{repo_name}' failed at org:'{org_name}': {e}","error")
            return None

def push_branches_and_tags(local_repo_path, push_url, token, force_push=False):
    try:
        # Remove any existing origin remote
        subprocess.run(['git', 'remote', 'rm', 'origin'], cwd=local_repo_path, check=True, stderr=subprocess.PIPE)
        
        # Extract the URL components to insert the token
        url_parts = push_url.split('://')
        if len(url_parts) == 2:
            protocol = url_parts[0]
            rest_of_url = url_parts[1]
            # Create authenticated URL with token
            authenticated_url = f"{protocol}://{token}@{rest_of_url}"
            log_and_print(f"...Adding remote with authentication token...")
        else:
            authenticated_url = push_url
            log_and_print(f"...URL format not recognized, using as is...")
            
        # Add the new origin with authentication
        subprocess.run(['git', 'remote', 'add', 'origin', authenticated_url], cwd=local_repo_path, check=True, stderr=subprocess.PIPE)
        
        # Set git config for larger HTTP post buffer to handle larger pushes
        log_and_print(f"...Setting git config for larger HTTP post buffer...")
        subprocess.run(['git', 'config', 'http.postBuffer', '524288000'], cwd=local_repo_path, check=True)
        
        # Enable verbose output for debugging
        log_and_print(f"...Pushing branches to repository with verbose output...")
        
        # Determine if force flag should be used
        force_flag = ['--force'] if force_push else []
        log_and_print(f"...Force push is {'enabled' if force_push else 'disabled'}...")
        
        # Try pushing branches with multiple attempts
        max_attempts = 3
        for attempt in range(1, max_attempts + 1):
            try:
                log_and_print(f"...Push attempt {attempt}/{max_attempts} for branches...")
                push_command = ['git', 'push', '--all', '-v'] + force_flag
                result = subprocess.run(push_command, cwd=local_repo_path, check=True, 
                                      stderr=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
                log_and_print(f"...Branch push output: {result.stdout}")
                break  # Success, exit the retry loop
            except subprocess.CalledProcessError as e:
                log_and_print(f"...Error on push attempt {attempt}: {e.stderr}", "error")
                if attempt < max_attempts:
                    log_and_print(f"...Waiting 5 seconds before retry...")
                    time.sleep(5)  # Wait before retrying
                else:
                    raise  # Re-raise the exception after all attempts fail
        
        # Try pushing tags with multiple attempts
        for attempt in range(1, max_attempts + 1):
            try:
                log_and_print(f"...Push attempt {attempt}/{max_attempts} for tags...")
                push_command = ['git', 'push', '--tags', '-v'] + force_flag
                result = subprocess.run(push_command, cwd=local_repo_path, check=True, 
                                      stderr=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
                log_and_print(f"...Tags push output: {result.stdout}")
                break  # Success, exit the retry loop
            except subprocess.CalledProcessError as e:
                log_and_print(f"...Error on tags push attempt {attempt}: {e.stderr}", "error")
                if attempt < max_attempts:
                    log_and_print(f"...Waiting 5 seconds before retry...")
                    time.sleep(5)  # Wait before retrying
                else:
                    raise  # Re-raise the exception after all attempts fail
        
        log_and_print(f"...Successfully pushed - code migration completed...", "success")
        return 'success'
    except subprocess.CalledProcessError as e:
        log_and_print(f"...Error while pushing branches and tags: {e}...","error")
        return 'failed'
    except Exception as e:
        ### Handle any other unforeseen exceptions
        log_and_print(f"...Unexpected error: {e}...","error")
        return 'failed'

def write_migration_summary(migration_summary_file_path, source_github_repo_name, target_github_repo_name, 
                           repo_migrated_status, adding_team='no-action', remove_user_status='no-action', 
                           dbranch_status='no-action', topic_status='no-action', collab_status='no-action'):
    file_exists = os.path.isfile(migration_summary_file_path)

    with open(migration_summary_file_path, mode='a', newline='') as csv_file:
        fieldnames = ['source_github_repo_name', 'target_github_repo_name', 'repo_migrated_status',
                     'adding_team', 'remove_user_status', 'dbranch_status', 'topic_status', 'collab_status']
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)

        if not file_exists:
            writer.writeheader()

        writer.writerow({
            'source_github_repo_name': source_github_repo_name,
            'target_github_repo_name': target_github_repo_name,
            'repo_migrated_status': repo_migrated_status,
            'adding_team': adding_team,
            'remove_user_status': remove_user_status,
            'dbranch_status': dbranch_status,
            'topic_status': topic_status,
            'collab_status': collab_status
        })

### Clean up local cloned directory 
def cleanup_local_directory(directory_path):
    if os.path.exists(directory_path) and 'repos' in directory_path:  # Only clean directories in repos folder
        log_and_print(f"...Cleaning up local repository directory: {directory_path}")
        try:
            for root, dirs, files in os.walk(directory_path, topdown=False):
                for name in files:
                    file_path = os.path.join(root, name)
                    try:
                        os.chmod(file_path, stat.S_IWRITE)  ### Make file writable
                        os.remove(file_path)
                    except Exception as e:
                        log_and_print(f"Error while cleanup : removing file {name}: {e}","error")

                for name in dirs:
                    dir_path = os.path.join(root, name)
                    try:
                        os.rmdir(dir_path)
                    except Exception as e:
                        log_and_print(f"Error while cleanup : removing directory {name}: {e}","error")

            os.rmdir(directory_path)
        except Exception as e:
            log_and_print(f"Error while clean up : removing final directory {directory_path}: {e}","error")

def manage_team_and_user(gh_target,org_repo_name, github_team, permission , user_name):
    log_and_print(F"...Adding team '{github_team}' to repo '{org_repo_name}' with permission '{permission}'")
    t_status , u_status = "no-action","no-action"
    try:
        ### Get the organization
        org_name, repo_name = extract_org_and_repo(org_repo_name)
        org = gh_target.get_organization(org_name)
        ### Retrieve the list of teams and find the one matching the slug
        team = None
        for t in org.get_teams():
            if t.name == github_team:
                team = t
                break

        log_and_print(f"...github team={team} found at organization '{org_name}' ")
        if team is None:
            log_and_print(f"...Error : Team '{github_team}' not found in organization '{org_name}'.","error")
            t_status = "not-found"
            # Return early if team is not found, skipping further operations
            return t_status, u_status
        ### Get the repository object
        repo = org.get_repo(repo_name)  ### Directly use the org object to get the repo
        
         ### Step 1: Check if the team is already added to the repository
        repo_teams = [t.name for t in repo.get_teams()]
        if github_team not in repo_teams:
            try:
                ### Add the team to the repository if not already added
                team.add_to_repos(repo)
                ### Set the team's permission on the repository using the provided permission
                team.update_team_repository(repo, permission) 
                log_and_print(f"...Successfully added team '{github_team}' to repository '{org_name}/{repo_name}' with '{permission}' permission...", "success")
                t_status = "success" 
            except Exception as e:
                log_and_print(f"...Error while adding team '{github_team}' to repository '{org_name}/{repo_name}' with '{permission}' permission: {e}", "error")
                t_status = "failed" ### Stop further execution if adding the team fails
        else:
            log_and_print(f"...Team '{github_team}' is already added to repository '{org_name}/{repo_name}'. Updating permission to '{permission}'.", "info")
            try:
                # Update the team's permission on the repository
                team.update_team_repository(repo, permission)
                log_and_print(f"...Successfully updated team '{github_team}' permission to '{permission}'.", "success")
                t_status = "success"
            except Exception as e:
                log_and_print(f"...Error while updating team permission: {e}", "error")
                t_status = "failed"
    except Exception as e:
        ### Log any error encountered during the process
        log_and_print(f"...Error while managing team '{github_team}' on repository '{org_name}/{repo_name}': {e}", "error")
        t_status = "failed" ### Stop further execution if there's any error


    ### Steps 2: Remove the specified user from the repository , if team added successfully 
    if t_status == "success":
        ### Get the current authenticated user
        current_user = gh_target.get_user()
        user_name = current_user.login  ### Get the username of the current user
        log_and_print(F"...Removing user '{user_name}' from the collaborators ; repo '{org_name}/{repo_name}' ")
        ### Remove the current user from the repository's collaborators
        try:
            ### Verify if the user exists in the repository's collaborators
            collaborators = repo.get_collaborators()
            if user_name in [user.login for user in collaborators]:
                repo.remove_from_collaborators(user_name)  ### Remove the current user
                log_and_print(f"...Successfully removed author '{user_name}' from repository '{org_name}/{repo_name}'...","success")
                u_status = "success"
            else:
                log_and_print(f"User '{user_name}' is not a collaborator on the repository.")
                u_status = "no-action"
        except Exception as e:
            log_and_print(f"...Error while removing author/current_user '{user_name}' from repository: {e}...","error")
            u_status = "failed"
    else:
        log_and_print(f"...Since '{t_status}' on GitHub Team status , no action taken on Colaborator/User [{user_name}] ...")
        u_status = "no-action"
    
    return t_status , u_status

### Adds a topic to the repository. If the topic already exists, it will not be added again.
def add_topics_to_repo(gh_target,org_repo_name, topics):
    try:
        log_and_print(f"...Adding topics '{topics}' to repo {org_repo_name}...")
        ### Get the repository
        repo = gh_target.get_repo(f"{org_repo_name}")
        ### Get the current topics of the repository
        current_topics = repo.get_topics()

        ### Split the comma-separated topics string into a list and remove extra spaces and empty topics
        new_topics = [topic.strip() for topic in topics.split(',') if topic.strip()]
        log_and_print(f"...New topics to be added: {new_topics}")
        
        ### Add the new topics if they're not already present
        updated = False
        for topic in new_topics:
            if topic and topic not in current_topics:
                current_topics.append(topic)
                updated = True
        ### If there are new topics, update the repository
        if updated:
            repo.replace_topics(current_topics)
            log_and_print(f"...Topics '{', '.join(new_topics)}' have been added to the repository.","success")
            return "success"
        else:
            log_and_print(f"...All specified topics are already present in the repository.","success")
            return "no-action"
    except Exception as e:
        log_and_print(f"...Error adding topic to repository: {str(e)}","error")
        return "failed"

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

### Checks if the specified branch exists in the repository. If it exists, set as a default branch.
def set_default_branch(gh_target,org_repo_name, branch_name,source_default_branch):
    ### Get the repository object
    try:
        ### Get repository
        repo = gh_target.get_repo(f"{org_repo_name}")
        ### Check if the branch exists
        try:
            branches = [branch.name for branch in repo.get_branches()]
            if branch_name not in branches:
                log_and_print(f"...Branch '{branch_name}' does not exist in repository '{org_repo_name}'.", "info")
                if source_default_branch in branches:
                    log_and_print(f"...Setting branch '{source_default_branch}' as default in target repo '{org_repo_name}'.", "info")
                    repo.edit(default_branch=source_default_branch)
                    return "branch_not_found_using_source"
                else:
                    log_and_print(f"...Neither '{branch_name}' nor '{source_default_branch}' exist. Using first available branch.", "info")
                    if branches:
                        repo.edit(default_branch=branches[0])
                        return "using_first_branch"
                    return "no_branches"
            ### Set the default branch
            log_and_print(f"...Setting Branch '{branch_name}' as default branch in target repository '{org_repo_name}'.", "info")
            repo.edit(default_branch=branch_name)
            log_and_print(f"...Successfully set '{branch_name}' as a default branch for repository '{org_repo_name}'.", "success")
            return "success"
        except Exception as branch_error:
            log_and_print(f"Error while setting branch: {str(branch_error)}", "error")
            return "branch_error"
    except Exception as e:
        log_and_print(f"Error accessing repository: {str(e)}", "error")
        return "failed"

### Get topics from a repository on GHES
def get_repo_topics(gh_sourcec, repo_name: str) -> str:
    log_and_print(f"...Getting Topics from repo - {repo_name}")
    try:
        repo = gh_sourcec.get_repo(repo_name)
        # Get topics (returns a list of topics)
        topics = repo.get_topics()
        # Convert the list of topics to a comma-separated string
        topics_csv = ", ".join(topics)
        log_and_print(f"...Topics at {repo_name} are [[[ {topics_csv} ]]] ")
        return topics_csv
    except GithubException as e:
        log_and_print(f"...Error fetching topics for {repo_name} : {e}")
        return ""  # Return an empty string in case of error
    
def get_default_branch(gh_source,full_source_repo_name):
    log_and_print(f"...Get source default branch name - {full_source_repo_name} : ")
    source_repo_obj = gh_source.get_repo(f"{full_source_repo_name}")
    ### Get the default branch
    default_branch = source_repo_obj.default_branch
    return default_branch

def get_source_repo_collaborators(gh_source, repo_name):
    """Get all collaborators and their permissions from the source repository."""
    log_and_print(f"...Getting collaborators from repo - {repo_name}")
    try:
        repo = gh_source.get_repo(repo_name)
        # Get collaborators with permissions
        collaborators = []
        for collab in repo.get_collaborators():
            # Get the collaborator's permission on this repository
            collab_permission = collab.permissions
            print(f"...Collaborator: {collab.login} - Permissions: {collab_permission}")
            permission = "pull"
            if collab.permissions.admin:
                permission = "admin"
            elif collab.permissions.maintain:
                permission = "maintain"
            elif collab.permissions.push:
                permission = "push"
            
            collaborators.append((collab.login, permission))
            log_and_print(f"...Found collaborator: {collab.login} with permission: {permission}")
        
        log_and_print(f"...Found {len(collaborators)} collaborators at {repo_name}")
        return collaborators
    except GithubException as e:
        log_and_print(f"...Error fetching collaborators for {repo_name}: {e}", "error")
        return []  # Return an empty list in case of error

def migrate_collaborators(gh_source, gh_target, source_repo_name, target_repo_name, collaborator_mappings):
    """Migrate collaborators from source repository to target repository using mapping."""
    log_and_print(f"...Starting collaborator migration from '{source_repo_name}' to '{target_repo_name}'...")
    
    # Get source repo collaborators with permissions
    source_collaborators = get_source_repo_collaborators(gh_source, source_repo_name)
    
    if not source_collaborators:
        log_and_print(f"...No collaborators found in source repository {source_repo_name}")
        return "no-action"
    
    # Get target repo
    try:
        target_repo = gh_target.get_repo(target_repo_name)
    except GithubException as e:
        log_and_print(f"...Error accessing target repository {target_repo_name}: {e}", "error")
        return "failed"
    
    # Track the status of collaborator addition
    status_counts = {"success": 0, "failed": 0, "skipped": 0}
    
    # Add mapped collaborators to target repo
    for source_user, permission in source_collaborators:
        # Check if the source user has a mapping
        if source_user in collaborator_mappings:
            target_user = collaborator_mappings[source_user]
            log_and_print(f"...Mapping collaborator {source_user} to {target_user} with permission {permission}")
            
            try:
                # Add the collaborator with the appropriate permission
                target_repo.add_to_collaborators(target_user, permission=permission)
                log_and_print(f"...Successfully added {target_user} with {permission} permission", "success")
                status_counts["success"] += 1
            except Exception as e:
                log_and_print(f"...Error adding collaborator {target_user}: {e}", "error")
                status_counts["failed"] += 1
        else:
            log_and_print(f"...No mapping found for source user {source_user}, skipping", "info")
            status_counts["skipped"] += 1
    
    # Log summary
    log_and_print(f"...Collaborator migration completed: {status_counts['success']} added, "
                 f"{status_counts['failed']} failed, {status_counts['skipped']} skipped")
    
    # Return status for migration summary
    if status_counts["success"] > 0:
        if status_counts["failed"] > 0:
            return "partial"
        return "success"
    elif status_counts["failed"] > 0:
        return "failed"
    else:
        return "no-action"

###  write to log file & same time print in console 
def log_and_print(message, log_level='info'):
    RED = '\033[31m'
    GREEN = '\033[32m'
    RESET = '\033[0m'
    ### Get the current datetime with seconds
    log_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M%S')
    ### Log the message to the file based on the log level
    if log_level == 'error':
        logging.error(f": {message}")
        print(f"{RED}{log_datetime}: {message} {RESET}") ### Print the message to the console with the formatted datetime & color 
    elif log_level == 'success':
        logging.info(f": {message}")  
        print(f"{GREEN}{log_datetime}: {message} {RESET}") ### Print the message to the console with the formatted datetime & color
    else:
        logging.info(f": {message}")
        print(f"{log_datetime}: {message}") ### Print the message to the console with the formatted datetime
    
def extract_org_and_repo(repo_str: str):
    # Split the string into org and repo name
    org_name, repo_name = repo_str.split('/')
    return org_name, repo_name      
### Get teams from a source repository
def get_source_repo_teams(gh_source, repo_name: str) -> list:
    log_and_print(f"...Getting Teams from repo - {repo_name}")
    try:
        repo = gh_source.get_repo(repo_name)
        # Get teams (returns a list of teams)
        teams = repo.get_teams()
        # Create a list of team name and permission pairs
        teams_with_permissions = []
        for team in teams:
            # Get the team's permission on this repository
            permission = team.permission
            teams_with_permissions.append((team.name, permission))
            log_and_print(f"...Found team: {team.name} with permission: {permission}")
        
        log_and_print(f"...Teams at {repo_name} are {teams_with_permissions}")
        return teams_with_permissions
    except GithubException as e:
        log_and_print(f"...Error fetching teams for {repo_name} : {e}")
        return []  # Return an empty list in case of error

def main():
    ### Setup argument parser for command-line flags
    parser = argparse.ArgumentParser(description=f"...Process POST migration validation for repositories...")
    parser.add_argument('-r', '--repo_file',type=str,required=True,help="Path to the CSV file containing list of repositories")
    parser.add_argument('-o', '--output_folder',type=str, default='./output', help="Path to the folder where the migration summary will be saved (default: './output').")
    parser.add_argument('-st', '--source_token_env', type=str, required=True, help="Environment variable name for Source GitHub personal access token")
    parser.add_argument('-dt', '--target_token_env', type=str, required=True, help="Environment variable name for Destination GitHub personal access token")
    parser.add_argument('-sc', '--source_cert_path', type=str, help="Path/location with filename of the Source GHES Certificate  ")
    parser.add_argument('-tc', '--target_cert_path', type=str, help="Path/location with filename of the Target GHEC Certificate ")
    parser.add_argument('-f', '--force', action='store_true', help="Force push to target repository, overwriting any existing content")
    parser.add_argument('-m', '--collab_map', type=str, help="Path to collaborator mapping file with format 'source_username::target_username'")
    args = parser.parse_args()
    ### Get the migration input filename from the argument
    INPUT_FILE_PATH = args.repo_file
    output_log_folder = args.output_folder
    ### Extract the base filename without the extension
    base_filename = os.path.splitext(os.path.basename(INPUT_FILE_PATH))[0]


    ### migration summary details file 
    migration_summary_file_path = f"{output_log_folder}/STATUS_{base_filename}_{current_datetime}.csv"
    ### Extract the directory part of the path
    summary_file_directory = os.path.dirname(migration_summary_file_path)
    ### Check if the directory exists, and if not, create it
    if not os.path.exists(summary_file_directory):
        os.makedirs(summary_file_directory)
    ### Check if the file already exists, and if so, delete it
    if os.path.exists(migration_summary_file_path):
        os.remove(migration_summary_file_path)
    
    ### Retrieve GitHub tokens from the specified environment variables
    source_token = os.getenv(args.source_token_env)
    if not source_token:
        raise ValueError(f"Environment variable '{args.source_token_env}' not set or empty")
    
    destination_token = os.getenv(args.target_token_env)
    if not destination_token:
        raise ValueError(f"Environment variable '{args.target_token_env}' not set or empty")

    # Set SSL verification based on certificate paths
    global SOURCE_VERIFY_SSL, TARGET_VERIFY_SSL
    SOURCE_VERIFY_SSL = args.source_cert_path if args.source_cert_path else False
    TARGET_VERIFY_SSL = args.target_cert_path if args.target_cert_path else False

    try:
        gh_source = Github(base_url=f"{GH_SOURCE_BASE_API_URL}", auth=Auth.Token(str(source_token)), verify=SOURCE_VERIFY_SSL)
        gh_target = Github(base_url=f"{GH_TARGET_BASE_API_URL}", auth=Auth.Token(str(destination_token)), verify=TARGET_VERIFY_SSL)
    except Exception as e:
        log_and_print(f"Error initializing GitHub clients: {str(e)}", "error")
        raise

    ### Log file name 
    migration_log_file = f"{output_log_folder}/LOG_{base_filename}_{current_datetime}.log"
    ### Extract the directory part of the path
    log_directory = os.path.dirname(migration_log_file)
    ### Check if the directory exists, and if not, create it
    if not os.path.exists(log_directory):
        os.makedirs(log_directory)
    ### Set up the logger
    logging.basicConfig(filename=f"{migration_log_file}",level=logging.INFO,format='%(asctime)s - %(levelname)s - %(message)s')

    log_and_print(f"...Migration repositories input file path = {INPUT_FILE_PATH}")
    ### Read repository mappings from the CSV file
    repo_mappings = load_repositories_from_file(INPUT_FILE_PATH)

    if not repo_mappings:
        log_and_print(f"*** No repositories found in the input file {INPUT_FILE_PATH}.","error")
        return

    # Load collaborator mappings if file is provided
    collaborator_mappings = {}
    if args.collab_map and os.path.exists(args.collab_map):
        collaborator_mappings = load_collaborator_mappings(args.collab_map)
    
    count = 1
    for source_org_repo_name, target_org_repo_name  in repo_mappings:
        print_migration_header(source_org_repo_name, phase="...Starting migration...",counter=count)
        log_and_print(f"...Repository: {source_org_repo_name} basic details:---")

        # Create repos directory in output folder if it doesn't exist
        repos_directory = os.path.join(output_log_folder, "repos")
        if not os.path.exists(repos_directory):
            os.makedirs(repos_directory)

        # Use repos directory for cloning
        local_repo_path = os.path.join(repos_directory, target_org_repo_name.replace('/', '_'))
        ### Cleanup previous work if it exists
        if os.path.exists(local_repo_path):
            log_and_print(f"...Directory '{local_repo_path}' already exists. Removing it.")
            cleanup_local_directory(local_repo_path)  ### Use manual cleanup

        ### Add a short delay after cleanup
        time.sleep(3)

        try:
            ### Clone using the source organization with authentication for private repositories
            log_and_print(f"...Cloning the source repository [{source_org_repo_name}] as a mirror to target repo '{target_org_repo_name}'...")
            # Construct authenticated URL for cloning
            base_url = GH_SOURCE_BASE_URL.replace('https://', '')
            clone_url = f"https://{source_token}@{base_url}/{source_org_repo_name}.git"
            log_and_print(f"...Using authenticated URL for private repository...")
            cloneresut = subprocess.run(['git', 'clone', '--mirror', clone_url, local_repo_path], check=True, stderr=subprocess.PIPE)
            
            # Get source repository visibility
            source_repo = gh_source.get_repo(source_org_repo_name)
            source_visibility = source_repo.visibility if hasattr(source_repo, 'visibility') else "private"
            log_and_print(f"...Source repository visibility: {source_visibility}")
            
            # Map source visibility to target visibility using the mapping dictionary
            target_visibility = VISIBILITY_MAPPING.get(source_visibility, "private")  # Default to private if mapping not found
            log_and_print(f"...Target repository visibility will be set to: {target_visibility}")
            
            # Create or update target repository with the mapped visibility
            target_repo = create_or_update_repo(gh_target, target_org_repo_name, visibility=target_visibility)
            mig_status = None
            if target_repo:
                mig_status = push_branches_and_tags(local_repo_path, target_repo.clone_url, destination_token, args.force)
                if mig_status == 'success':
                    log_and_print("...Repository code , branches and tags pushed successfully to the target ...")
                else:
                    log_and_print("...Error while Pushing code , branches and tags to the target ...","error")
                ### Cleanup local directory after migration
                cleanup_local_directory(local_repo_path)
            else:
                log_and_print(f"...ERROR - Repository '{target_org_repo_name}' could not be created or updated.please check and rerun")
                continue  ### Skip to the next repo
        except subprocess.CalledProcessError as e:
            log_and_print(f"...Error during git clone: {e}...","error")
            log_and_print(f"...Cloning error output: {e.stderr}","error")
            continue  ### Skip to the next repo
        except Exception as e:
            log_and_print(f"...Error while migrating repository '{source_org_repo_name}': {e}...","error")

            
        ###-----------------------------------------------

        CURRENT_SCRIPT_USER = gh_target.get_user()
        ### Function call to adds a GitHub team and removes the current collaborator from that repository
        
        add_team_status = 'no-action'
        remove_user_status = 'no-action'
        
        # Get source repo team names with permissions
        source_teams_with_permissions = get_source_repo_teams(gh_source, source_org_repo_name)
        log_and_print(f"...Source repository teams with permissions: {source_teams_with_permissions}")
        
        # Process each team from the source repository
        for team_name, team_permission in source_teams_with_permissions:
            if team_name:
                log_and_print(f"...Adding team '{team_name}' with permission '{team_permission}' from source repository")
                add_team_status, remove_user_status = manage_team_and_user(
                    gh_target, target_org_repo_name, team_name, team_permission, CURRENT_SCRIPT_USER
                )
        
        # Also add the common team if specified
        if GH_COMMON_TEAM_NAME and GH_COMMON_TEAM_NAME.strip():
            log_and_print(f"...Adding common team '{GH_COMMON_TEAM_NAME}' with permission '{GH_TEAM_PERMISSION}'")
            add_team_status, remove_user_status = manage_team_and_user(
                gh_target, target_org_repo_name, GH_COMMON_TEAM_NAME, GH_TEAM_PERMISSION, CURRENT_SCRIPT_USER
            )
        
        if not source_teams_with_permissions and not (GH_COMMON_TEAM_NAME and GH_COMMON_TEAM_NAME.strip()):
            log_and_print("Skipping team management as no valid team names are provided")

        ###-----------------------------------------------
        source_repo_default_branch = get_default_branch(gh_source,source_org_repo_name) 
        log_and_print(f"...'[{source_repo_default_branch}]' is default branch at source repo '{source_org_repo_name}' ...")
        ### Function call to Checks if the specified branch exists in the repository. If it exists, then set as a default branch.
        dbranch_status = set_default_branch(gh_target,target_org_repo_name, TARGET_DEFAULT_BRANCH_NAME,source_repo_default_branch)

        ###-----------------------------------------------
        # Get source repo topic names 
        s_topics = get_repo_topics(gh_source,source_org_repo_name)
        ### Adding topic to target repository 
        if GH_COMMOM_TOPIC_NAMES and GH_COMMOM_TOPIC_NAMES.strip(): 
            final_topic_names = f"{GH_COMMOM_TOPIC_NAMES},{s_topics}"
        else:
            final_topic_names = f"{s_topics}"
        topic_status = add_topics_to_repo(gh_target,target_org_repo_name, final_topic_names)

        ###-----------------------------------------------
        ### Migrate descriptions for the specified repository 
        migrate_repository_descriptions(source_org_repo_name,target_org_repo_name,gh_source,gh_target)

        ###-----------------------------------------------
        ### Migrate collaborators if mapping file was provided
        collab_status = 'no-action'
        if collaborator_mappings:
            collab_status = migrate_collaborators(gh_source, gh_target, source_org_repo_name, target_org_repo_name, collaborator_mappings)
            log_and_print(f"...Collaborator migration status: {collab_status}")

        ###-----------------------------------------------
        ### Writing the status of above migrations to summary report for review 
        write_migration_summary(migration_summary_file_path,source_org_repo_name, target_org_repo_name, mig_status,add_team_status,remove_user_status,dbranch_status,topic_status,collab_status)
        
        log_and_print(f"... END ({count})...Migration completed for source repo '{source_org_repo_name}' to Target repo '{target_org_repo_name}' ...")
        count+= 1
        log_and_print(f"..........................................................................................................")
    log_and_print("*****************... Migration Process Completed... Review Status & log file... *****************","success")


### ---main program starts here ---
if __name__ == "__main__":
    ### Source GH Base GitHub URL
    GH_SOURCE_BASE_URL = "https://github.com"
    # GH_SOURCE_BASE_API_URL = f"{GH_SOURCE_BASE_URL}/api/v3"
    GH_SOURCE_BASE_API_URL = "https://api.github.com"

    ### Target GH Base GitHub URL
    GH_TARGET_BASE_URL = "https://github.com"
    GH_TARGET_BASE_API_URL = "https://api.github.com"
    
    # Visibility mapping from source to target
    VISIBILITY_MAPPING = {
        'private': 'private',
        'internal': 'internal',
        'public': 'public'  
    }

    ### Specific hardcoded values to be cleaned up 
    TARGET_DEFAULT_BRANCH_NAME = ""
    GH_COMMOM_TOPIC_NAMES = ""
    GH_COMMON_TEAM_NAME = ""
    GH_TEAM_PERMISSION = ""

    ### repository input file delimiter 
    INPUT_FILE_DELIMITER = "::"

    ### Get the current date and time, and format it
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')

    main()