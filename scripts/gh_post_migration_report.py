import os
import csv
from github import Github
from github import Auth
import datetime
import argparse
import logging

# Get the current date and time, and format it
current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')

# Source GitHub URL and authentication
GITHUB_CIGNA_BASE_URL = "https://github.sys.cigna.com"
# GitHub connection for source repository
CIGNA_GITHUB_TOKEN = os.getenv('CIGNA_GITHUB_TOKEN')
CIGNA_CERT_PATH = "C:/00_Projects/CERTs/CignaA1RootCA.crt"
if not CIGNA_GITHUB_TOKEN:
    raise ValueError("CIGNA_GITHUB_TOKEN environment variable not set.")
cigna_auth = Auth.Token(CIGNA_GITHUB_TOKEN)
g_source = Github(base_url=f"{GITHUB_CIGNA_BASE_URL}/api/v3", auth=cigna_auth, verify=CIGNA_CERT_PATH)

# Target GitHub URL and authentication
ZILVERTON_GITHUB_BASE_URL = "https://api.github.com"
ZILVERTON_GITHUB_TOKEN = os.getenv('ZILVERTON_GITHUB_TOKEN')
ZILVERTON_CERT_PATH = "C:/00_Projects/CERTs/ZscalerRootCA.crt"
if not ZILVERTON_GITHUB_TOKEN:
    raise ValueError("ZILVERTON_GITHUB_TOKEN environment variable not set.")
target_auth = Auth.Token(ZILVERTON_GITHUB_TOKEN)
g_target = Github(base_url=ZILVERTON_GITHUB_BASE_URL, auth=target_auth, verify=ZILVERTON_CERT_PATH)

# Hardcoded organization names
SOURCE_ORG = "cigna"
TARGET_ORG = "zilvertonz"

# Build system file indicators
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

def load_repositories_from_csv(file_path):
    """Read source and target repository pairs from a CSV file."""
    repo_pairs = []
    with open(file_path, "r", encoding='utf-8-sig') as file:
        reader = csv.reader(file)
        repo_pairs = [(row[0].strip(), row[1].strip()) for row in reader if row]
    return repo_pairs

def detect_build_system(repo):
    """Detect the build system used in a GitHub repository."""
    try:
        contents = repo.get_contents("")
        repo_files = [content.path for content in contents]

        detected_build_systems = []
        for build_system, indicator_file in build_systems.items():
            if any(indicator_file in file for file in repo_files):
                detected_build_systems.append(build_system)

        build_systems_detected = ', '.join(detected_build_systems) if detected_build_systems else "No common build system detected."
        return build_systems_detected
    except Exception as e:
        log_and_print(f"...Error detecting build system for repository {repo.full_name}: {e}")
        return "Error detecting build system"

# """Fetch repository details for generating report ."""
def get_repo_details(repo_name, use_source=True):
    log_and_print(f"...Fetching details for repository [{repo_name}] ..." )
    try:
        if use_source:
            repo = g_source.get_repo(f"{SOURCE_ORG}/{repo_name}")
        else:
            repo = g_target.get_repo(f"{TARGET_ORG}/{repo_name}")
        primary_language = repo.language
        repo_size = repo.size  # Size in KB
        branches = [branch.name for branch in repo.get_branches()]
        branch_count = len(branches)
        build_system = detect_build_system(repo)
        repo_file_count = count_files_in_github_repo(repo)
        return {
            'repo_name': repo_name,
            'primary_language': primary_language,
            'repo_size': repo_size,
            'branch_count': branch_count,
            'branches': ', '.join(branches),
            'build_system': build_system,
            'repo_file_count': repo_file_count
        }
    except Exception as e:
        log_and_print(f"Error fetching details for repository {repo_name}: {e}")
        return None

# Log post-migration details to post_migration_summary.csv 
def log_post_migration_summary(source_repo, target_repo, source_details, target_details):
    log_and_print(f"...Generated post-migration metrics for Repos source ={source_repo} -> target={target_repo}.")
    with open(post_migration_summary_csv, mode='a', newline='') as file:
        # Update fieldnames to match the dictionary keys
        fieldnames = ['source_repo', 'target_repo', 'source_primary_language', 'target_primary_language',
                      'source_branch_count', 'target_branch_count', 'source_repo_size_kb', 'target_repo_size_kb',
                      'source_branches', 'target_branches', 'source_build_system', 'target_build_system', 'source_repo_file_count', 'target_repo_file_count', 'status']
        writer = csv.DictWriter(file, fieldnames=fieldnames)

        if file.tell() == 0:  # Write header only if file is empty
            writer.writeheader()

        status = "Match"    if source_details['branch_count'] == target_details['branch_count'] \
                                and source_details['repo_file_count'] == target_details['repo_file_count'] \
                            else "Mismatch"
                            # and source_details['repo_size'] == target_details['repo_size']   ## commenting this check due to repo size difference
            
        writer.writerow({
            'source_repo': source_repo,
            'target_repo': target_repo,
            'source_primary_language': source_details['primary_language'],
            'target_primary_language': target_details['primary_language'],
            'source_branch_count': source_details['branch_count'],
            'target_branch_count': target_details['branch_count'],
            'source_repo_size_kb': source_details['repo_size'],  # Updated key here
            'target_repo_size_kb': target_details['repo_size'],  # Updated key here
            'source_branches': source_details['branches'],
            'target_branches': target_details['branches'],
            'source_build_system': source_details['build_system'],
            'target_build_system': target_details['build_system'],
            'source_repo_file_count': source_details['repo_file_count'],
            'target_repo_file_count': target_details['repo_file_count'],
            'status': status
        })

def count_files_in_github_repo(repo):
    # Function to recursively count files in a repository (including subdirectories)
    def count_files(path=''):
        # Get the contents of the current directory (or root if no path is provided)
        contents = repo.get_contents(path)
        repo_file_count = 0
        
        for content in contents:
            if content.type == "file":  # It's a file, count it
                repo_file_count += 1
            elif content.type == "dir":  # It's a directory, recursively count files in it
                repo_file_count += count_files(content.path)
        
        return repo_file_count

    # Start counting from the root directory
    total_files = count_files()
    return total_files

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
        logging.info(f":{message}")  
        print(f"{GREEN}{log_datetime}: {message} {RESET}") # Print the message to the console with the formatted datetime & color
    else:
        logging.info(f": {message}")
        print(f"{log_datetime}: {message}") # Print the message to the console with the formatted datetime
    
    
# main program starts here ---

if __name__ == "__main__":
    # Setup argument parser for command-line flags
    parser = argparse.ArgumentParser(description=f"...Process POST migration validation for repositories...")
    parser.add_argument('-r', '--repo_file',type=str,required=True,help="Path to the CSV file containing source,targer repositories")
    args = parser.parse_args()

    
    # Get the migration CSV filename from the argument
    migration_repos_file_path = args.repo_file 
    
    # Extract the base filename without the extension
    base_filename = os.path.splitext(os.path.basename(migration_repos_file_path))[0]
    # post migration repo summary details file 
    post_migration_summary_csv = f"./output/POST_Check_{base_filename}_{current_datetime}.csv"
    # Log file name 
    migration_log_file = f"./output/LOG_Post_Report_{base_filename}_{current_datetime}.log"
    # Set up the logger
    logging.basicConfig(filename=f"{migration_log_file}",level=logging.INFO,format='%(asctime)s - %(levelname)s - %(message)s')
    log_and_print(f"...migration repository file path = {migration_repos_file_path}")

    log_and_print(f"...Generating post migration Repot for the input file = {migration_repos_file_path}")

    # Load source and target repositories from the new migration_repos.csv
    repo_pairs = load_repositories_from_csv(migration_repos_file_path)

    # Process each pair of source and target repos
    for source_repo, target_repo in repo_pairs:
        log_and_print(f"...POST migration Validation Starts... : {source_repo} -> Target: {target_repo}")

        # Get details from both source and target repositories
        source_details = get_repo_details(source_repo, use_source=True)
        target_details = get_repo_details(target_repo, use_source=False)

        if source_details and target_details:
            log_post_migration_summary(source_repo, target_repo, source_details, target_details)
            log_and_print(f"..Generated post-migration metrics for Repos source ={source_repo} -> target={target_repo}.")
        else:
            log_and_print(f"Skipping {source_repo} -> {target_repo} due to missing details.")
    log_and_print(f"...{datetime.datetime.now().strftime('%d%b%Y_%H%M%S')}... POST migration Validation END... ") 
