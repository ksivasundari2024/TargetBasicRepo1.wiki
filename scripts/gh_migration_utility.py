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

def print_separator_with_repo_name(repo_name, phase="...Starting Migration...", total_length=200, counter=None):
    """Prints a separator line with a message for the repository, phase, and an optional counter."""
    ### If a counter is provided, add it to the phase text
    counter_display = f"({counter})" if counter is not None else ""
    ### Create the message to display, including the counter if provided
    repo_display = f" {counter_display} ...{phase} for [{repo_name}] ... "
    ### Calculate the number of equal signs needed to balance the message
    num_equals = total_length - len(repo_display)
    ### Split the equal signs evenly between left and right, ensuring balance
    left_equals = num_equals // 2
    right_equals = num_equals - left_equals
    ### Print the formatted separator with the message centered
    log_and_print(f"\n{'=' * left_equals}{repo_display}{'=' * right_equals}\n")

def detect_language_and_build_system(gh_source,org_repo_name):
    try:
        repo = gh_source.get_repo(org_repo_name)
        primary_language = repo.language

        contents = repo.get_contents("")
        repo_files = [content.path for content in contents]
        
        detected_build_systems = []
        for build_system, indicator_file in build_systems.items():
            if any(indicator_file in file for file in repo_files):
                detected_build_systems.append(build_system)
        
        build_systems_detected = ', '.join(detected_build_systems) if detected_build_systems else "No common build system detected."

        return primary_language, build_systems_detected
    except Exception as e:
        log_and_print(f"...Error while fetching repository data for {org_repo_name}: {e}","error")
        return None, None
    
def load_repositories_from_file(repo_file_path):
    repos = []
    try:
        with open(repo_file_path, "r", encoding='utf-8-sig') as file:
            for line in file:
                source_repo, target_repo,target_topic = line.strip().split(INPUT_FILE_DELIMITER)
                repos.append((source_repo, target_repo,target_topic))
    except Exception as e:
        log_and_print(f"...Error reading the file {repo_file_path}: {e}","error")
    return repos

def create_or_update_repo(gh_target,org_repo_name):
    try:
        log_and_print(f"...Creating Target Repository '{org_repo_name}' ...")
        # repo = gh_target.get_organization(org_name).get_repo(repo_name)
        repo = gh_target.get_repo(f"{org_repo_name}")
        log_and_print(f"...Repository '{org_repo_name}' already exists. Updating...")
        return repo
    except Exception:
        try:
            org_name, repo_name = extract_org_and_repo(org_repo_name)
            log_and_print(f"...Creating repository '{repo_name}' under organization '{org_name}'...")
            repo = gh_target.get_organization(org_name).create_repo(repo_name, private=False, visibility="internal") 
            # repo = gh_target.create_repo(f"{org_name}/{repo_name}", private=False, visibility="internal") 
            log_and_print(f"***Repository '{repo.name}' created successfully.","success")
            return repo
        except Exception as e:
            log_and_print(f"...Error while creating repository '{repo_name}' failed at org:'{org_name}': {e}","error")
            return None

def push_branches_and_tags(local_repo_path, push_url):
    try:
        subprocess.run(['git', 'remote', 'rm', 'origin'], cwd=local_repo_path, check=True)
        subprocess.run(['git', 'remote', 'add', 'origin', push_url], cwd=local_repo_path, check=True)

        log_and_print(f"...Pushing branches and tags to '{push_url}'...")
        subprocess.run(['git', 'push', '--all'], cwd=local_repo_path, check=True)
        subprocess.run(['git', 'push', '--tags'], cwd=local_repo_path, check=True)
        log_and_print(f"...Successfully pushed - code migration completed...","success")
        return 'success'
    except subprocess.CalledProcessError as e:
        log_and_print(f"...Error while pushing branches and tags: {e}...","error")
        return 'failed'
    except Exception as e:
        ### Handle any other unforeseen exceptions
        log_and_print(f"...Unexpected error: {e}...","error")
        return 'failed'

def write_migration_summary(migration_summary_file_path,source_github_repo_name, target_github_repo_name, repo_migrated_status,adding_team='no-action',remove_user_status='no-action',dbranch_status='no-action',topic_status='no-action'):
    file_exists = os.path.isfile(migration_summary_file_path)

    with open(migration_summary_file_path, mode='a', newline='') as csv_file:
        fieldnames = ['source_github_repo_name', 'target_github_repo_name', 'repo_migrated_status','adding_team','remove_user_status','dbranch_status','topic_status']
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)

        if not file_exists:
            writer.writeheader()

        writer.writerow({
            'source_github_repo_name': source_github_repo_name,
            'target_github_repo_name': target_github_repo_name,
            'repo_migrated_status': repo_migrated_status,
            'adding_team': adding_team,
            'remove_user_status': remove_user_status,
            'dbranch_status':dbranch_status,
            'topic_status': topic_status
        })

### Clean up local cloned directory 
def cleanup_local_directory(directory_path):
    if os.path.exists(directory_path):
        log_and_print(f"...Cleaning up local directory: {directory_path}")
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
    log_and_print(F"...Adding team '{github_team}' to repo '{org_repo_name}' ")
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
        ### Get the repository object
        repo = org.get_repo(repo_name)  ### Directly use the org object to get the repo
        
         ### Step 1: Check if the team is already added to the repository
        repo_teams = [t.name for t in repo.get_teams()]
        if github_team not in repo_teams:
            try:
                ### Add the team to the repository if not already added
                team.add_to_repos(repo)
                ### Set the team's permission on the repository
                team.update_team_repository(repo, permission) 
                log_and_print(f"...Successfully added team '{github_team}' to repository '{org_name}/{repo_name}' with '{permission}' permission...", "success")
                t_status = "success" 
            except Exception as e:
                log_and_print(f"...Error while adding team '{github_team}' to repository '{org_name}/{repo_name}' with '{permission}' permission: {e}", "error")
                t_status = "failed" ### Stop further execution if adding the team fails
        else:
            log_and_print(f"...Team '{github_team}' is already added to repository '{org_name}/{repo_name}'. Skipping addition.", "success")
            t_status = "no-action"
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

### Checks if the specified branch exists in the repository. If it exists, set as a default branch.
def set_default_branch(gh_target,org_repo_name, branch_name,source_default_branch):
    ### Get the repository object
    try:
        ### Get repository
        # repo = gh_target.get_organization(org_name).get_repo(repo_name)
        repo = gh_target.get_repo(f"{org_repo_name}")
        ### Check if the branch exists
        if branch_name not in [branch.name for branch in repo.get_branches()]:
            log_and_print(f"...Branch '{branch_name}' does not exist in repository '{org_repo_name}'.", "info")
            log_and_print(f"...So setting branch '{source_default_branch}' as default in target repo '{org_repo_name}'.", "info")
            repo.edit(default_branch=source_default_branch)
            return "branch_not_found"
        ### Set the default branch
        log_and_print(f"...Setting Branch '{branch_name}' as default branch in target repository '{org_repo_name}'.", "info")
        repo.edit(default_branch=branch_name)
        log_and_print(f"...Successfully set '{branch_name}' as a default branch at for repository '{org_repo_name}'.", "success")
        return "success"
    except Exception as e:
        log_and_print(f"Error: while setting set '{branch_name}' as a default branch at for repository '{org_repo_name} ::: {str(e)}", "error")
        return "failed"
    
### Adds a topic to the repository. If the topic already exists, it will not be added again.
def add_topics_to_repo(gh_target,org_repo_name, topics):
    try:
        log_and_print(f"...Adding topics '{topics} to repo {org_repo_name}...")
        ### Get the repository
        repo = gh_target.get_repo(f"{org_repo_name}")
        ### Get the current topics of the repository
        current_topics = repo.get_topics()

        ### Split the comma-separated topics string into a list and remove extra spaces
        new_topics = [topic.strip() for topic in topics.split(',')]
        log_and_print(f"...New topics to be added : {new_topics}")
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
            return "succes"
        else:
            log_and_print(f"...All specified topics are already present in the repository.","success")
            return "no-action"
    except Exception as e:
        log_and_print(f"...Error adding topic to repository: {str(e)}","error")
        return "failed"

def get_default_branch(gh_source,full_source_repo_name):
    log_and_print(f"...Get source default branch name - {full_source_repo_name} : ")
    source_repo_obj = gh_source.get_repo(f"{full_source_repo_name}")
    ### Get the default branch
    default_branch = source_repo_obj.default_branch
    return default_branch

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
    
### Migrate descriptions from source and destination github rep 
def migrate_repository_descriptions(source_repo,target_repo, gh_source_obj, gh_destination_obj):
    log_and_print(f"...Description migration from source repo '{source_repo}' to target repo '{target_repo}' ")
    ### Get the current date and time, and format it
    migrated_datetime = datetime.datetime.now().strftime('%m-%d-%Y')
    try:
        ### Fetch source repository
        source_repo = gh_source_obj.get_repo(source_repo)
        s_description = source_repo.description or " "
        log_and_print(f"...Source Repo description ['{s_description}']")

        ### Fetch destination repository
        dest_repo = gh_destination_obj.get_repo(target_repo)
        ### Append target repo description with Migration date 
        t_description = f"{s_description} - (Date Migrated: {migrated_datetime})"

        ### Update the repository description in the destination
        dest_repo.edit(description=t_description)
        log_and_print(f"...Successfully updated description ['{t_description}'] to {target_repo}")
        
    except Exception as e:
        log_and_print(f"...ERROR: Failed to update description for source: {source_repo} -> destination: {target_repo}: Error: [{e}]...","error")

# Function to get topics from a repository on GHES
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
    
# Extract repo name & org name from repo string format 'org_name/repo_name'  
def extract_org_and_repo(repo_str: str):
    # Split the string into org and repo name
    org_name, repo_name = repo_str.split('/')
    return org_name, repo_name      

def main():
    ### Setup argument parser for command-line flags
    parser = argparse.ArgumentParser(description=f"...Process POST migration validation for repositories...")
    parser.add_argument('-r', '--repo_file',type=str,required=True,help="Path to the CSV file containing list of repositories")
    parser.add_argument('-o', '--output_folder',type=str, default='./output', help="Path to the folder where the migration summary will be saved (default: './output').")
    parser.add_argument('-st', '--source_token_env', type=str, required=True, help="Environment variable name for Source GitHub personal access token")
    parser.add_argument('-dt', '--target_token_env', type=str, required=True, help="Environment variable name for Destination GitHub personal access token")
    parser.add_argument('-sc', '--source_cert_path', type=str, help="Path/location with filename of the Source GHES Certificate  ")
    parser.add_argument('-tc', '--target_cert_path', type=str, help="Path/location with filename of the Target GHEC Certificate ")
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
    destination_token = os.getenv(args.target_token_env)
    ### Retrieve certificate path from the specified environment variables
    SOURCE_CERT_PATH = args.source_cert_path
    TARGET_CERT_PATH = args.target_cert_path
    ### Initialize PyGitHub clients
    if not SOURCE_CERT_PATH:
        raise ValueError("SOURCE_CERT_PATH environment variable not set.")
    gh_source = Github(base_url=f"{GH_SOURCE_BASE_API_URL}", auth=Auth.Token(source_token), verify=SOURCE_CERT_PATH)

    if not TARGET_CERT_PATH:
        raise ValueError("TARGET_CERT_PATH environment variable not set.")
    gh_target = Github(base_url=f"{GH_TARGET_BASE_API_URL}", auth=Auth.Token(destination_token), verify=TARGET_CERT_PATH)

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

    count = 1
    for source_org_repo_name, target_org_repo_name , additional_topic_name in repo_mappings:
        print_separator_with_repo_name(source_org_repo_name, phase="Starting migration",counter=count)
        log_and_print(f"...Repository: {source_org_repo_name} basic details:---")
        primary_language, build_system = detect_language_and_build_system(gh_source,source_org_repo_name)
        log_and_print(f"...- Primary Language: {primary_language}")
        log_and_print(f"...- Build System(s): {build_system}")

        local_repo_path = os.path.join(os.getcwd(), target_org_repo_name)
        ### Cleanup previous work if it exists
        if os.path.exists(local_repo_path):
            log_and_print(f"...Directory '{local_repo_path}' already exists. Removing it.")
            cleanup_local_directory(local_repo_path)  ### Use manual cleanup

        ### Add a short delay after cleanup
        time.sleep(3)

        try:
            ### Clone using the source organization
            log_and_print(f"...Cloning the source repository [{source_org_repo_name}] as a mirror to target repo '{target_org_repo_name}'...")
            cloneresut = subprocess.run(['git', 'clone', '--mirror', f'{GH_SOURCE_BASE_URL}/{source_org_repo_name}.git', local_repo_path], check=True)
            target_repo = create_or_update_repo(gh_target,target_org_repo_name)
            mig_status = None
            if target_repo:
                mig_status = push_branches_and_tags(local_repo_path, target_repo.clone_url)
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
            log_and_print(f"...Cloning output::: {cloneresut.stderr} ","error")
            continue  ### Skip to the next repo
        except Exception as e:
            log_and_print(f"...Error while migrating repository '{source_org_repo_name}': {e}...","error")

            
        ###-----------------------------------------------

        CURRENT_SCRIPT_USER = gh_target.get_user()
        ### Function call to adds a GitHub team and removes the current collaborator from that repository
        add_team_status,remove_user_status = manage_team_and_user(gh_target,target_org_repo_name, GH_COMMON_TEAM_NAME, GH_TEAM_PERMISSION , CURRENT_SCRIPT_USER)

        ###-----------------------------------------------
        source_repo_default_branch = get_default_branch(gh_source,source_org_repo_name) 
        log_and_print(f"...'[{source_repo_default_branch}]' is default branch at source repo '{source_org_repo_name}' ...")
        ### Function call to Checks if the specified branch exists in the repository. If it exists, then set as a default branch.
        dbranch_status = set_default_branch(gh_target,target_org_repo_name, TARGET_DEFAULT_BRANCH_NAME,source_repo_default_branch)

        ###-----------------------------------------------
        # Get source repo topic names 
        s_topics = get_repo_topics(gh_source,source_org_repo_name)
        ### Adding topic to target repository 
        final_topic_names = f"{GH_COMMOM_TOPIC_NAMES},{additional_topic_name},{s_topics}"
        topic_status = add_topics_to_repo(gh_target,target_org_repo_name, final_topic_names)

        ###-----------------------------------------------
        ### Migrate descriptions for the specified repository 
        migrate_repository_descriptions(source_org_repo_name,target_org_repo_name,gh_source,gh_target)

        ###-----------------------------------------------
        ### Writing the status of above migrations to summary report for review 
        write_migration_summary(migration_summary_file_path,source_org_repo_name, target_org_repo_name, mig_status,add_team_status,remove_user_status,dbranch_status,topic_status)
        
        log_and_print(f"... END ({count})...Migration completed for source repo '{source_org_repo_name}' to Target repo '{target_org_repo_name}' ...")
        count+= 1
        log_and_print(f"..........................................................................................................")
    log_and_print("*****************... Migration Process Completed... Review Status & log file... *****************")


### ---main program starts here ---
if __name__ == "__main__":
    ### Source GH Base GitHub URL
    GH_SOURCE_BASE_URL = "https://github.sys.cigna.com/"
    GH_SOURCE_BASE_URL = "https://github.com"
    GH_SOURCE_BASE_API_URL = f"{GH_SOURCE_BASE_URL}/api/v3"
    ### Target GH Base GitHub URL
    GH_TARGET_BASE_API_URL = "https://api.github.com"

    ### repository input file delimiter 
    INPUT_FILE_DELIMITER = "::"

    ### Get the current date and time, and format it
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')

    ### Build system file indicators
    build_systems = {
        'maven': 'pom.xml',
        'gradle': 'build.gradle',
        'npm': 'package.json',
        'yarn': 'yarn.lock',
        'make': 'Makefile',
        'cmake': 'CMakeLists.txt',
        'bazel': 'BUILD',
        'go': 'go.mod',
        'rust': 'Cargo.toml',
        'python_setuptools': 'setup.py',
        'python_pip': 'requirements.txt',
        'python_pyproject': 'pyproject.toml',
        'ruby_bundler': 'Gemfile',
        'ruby_gem': '.gemspec',
        'dotNET_CS': '.csproj',
        'dotNET_VB': '.vbproj',
        'dotNET_FS': '.fsproj',
        'dotNET_Solution': '.sln',
        'dotNET_SDK': 'global.json',
        'dotNET_NuGet': 'packages.config'
    }
    TARGET_DEFAULT_BRANCH_NAME = "develop"
    GH_COMMOM_TOPIC_NAMES = "mto-devops"
    GH_COMMON_TEAM_NAME = "O_GTHB_GOVTDEVOPS-OWNERS"
    GH_TEAM_PERMISSION = "admin"
    main()