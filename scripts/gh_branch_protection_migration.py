import os
import sys
import json
import time
import csv
import logging
import argparse
import warnings
import urllib3
import requests
import datetime
from github import Github
from github import Auth
from github.GithubException import GithubException
from typing import Dict, List, Any, Optional

# Global variables for tokens
SOURCE_TOKEN = None
TARGET_TOKEN = None

# Global variables for SSL verification
SOURCE_VERIFY_SSL = False
TARGET_VERIFY_SSL = False

# Global variables for API URLs
GH_SOURCE_BASE_URL = "https://github.com"
GH_SOURCE_BASE_API_URL = "https://api.github.com"
GH_TARGET_BASE_URL = "https://github.com"
GH_TARGET_BASE_API_URL = "https://api.github.com"

# Repository input file delimiter
INPUT_FILE_DELIMITER = "::"

# Disable InsecureRequestWarning messages
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
warnings.filterwarnings("ignore", category=urllib3.exceptions.InsecureRequestWarning)
requests.packages.urllib3.disable_warnings(requests.packages.urllib3.exceptions.InsecureRequestWarning)

def print_separator_with_repo_name(repo_name, phase="...Starting Migration...", total_length=100, counter=None):
    """Prints a separator line with a message for the repository, phase, and an optional counter."""
    counter_display = f"({counter})" if counter is not None else ""
    repo_display = f" {counter_display} ...{phase} for [{repo_name}] ... "
    num_equals = total_length - len(repo_display)
    left_equals = num_equals // 2
    right_equals = num_equals - left_equals
    log_and_print(f"\n{'=' * left_equals}{repo_display}{'=' * right_equals}\n")

def log_and_print(message, log_level='info'):
    """Log and print messages with formatting based on log level.
    
    Args:
        message: The message to log and print
        log_level: The log level ('info', 'error', 'success', 'warning')
    """
    RED = '\033[31m'
    GREEN = '\033[32m'
    YELLOW = '\033[33m'
    RESET = '\033[0m'
    
    log_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M%S')
    
    if log_level == 'error':
        logging.error(f": {message}")
        print(f"{RED}{log_datetime}: {message} {RESET}")
    elif log_level == 'success':
        logging.info(f": {message}")
        print(f"{GREEN}{log_datetime}: {message} {RESET}")
    elif log_level == 'warning':
        logging.warning(f": {message}")
        print(f"{YELLOW}{log_datetime}: {message} {RESET}")
    else:
        logging.info(f": {message}")
        print(f"{log_datetime}: {message}")

def load_repositories_from_file(repo_file_path, delimiter="::"):
    """Load repository mappings from a file."""
    repos = []
    try:
        with open(repo_file_path, "r", encoding='utf-8-sig') as file:
            for line in file:
                line = line.strip()
                if line and not line.startswith('#'):  # Skip empty lines and comments
                    source_repo, target_repo = line.split(delimiter)
                    repos.append((source_repo.strip(), target_repo.strip()))
    except Exception as e:
        log_and_print(f"...Error reading the file {repo_file_path}: {e}", "error")
    return repos

def get_github_headers(token: str) -> Dict[str, str]:
    """Return headers for GitHub API requests."""
    return {
        'Authorization': f'token {token}',
        'Accept': 'application/vnd.github.v3+json',
        'Content-Type': 'application/json'
    }

def get_protected_branches(repo: str, token: str) -> List[str]:
    """Get list of protected branches for a repository."""
    base_api_url = GH_SOURCE_BASE_API_URL if token == SOURCE_TOKEN else GH_TARGET_BASE_API_URL
    url = f'{base_api_url}/repos/{repo}/branches?protected=true'
    response = requests.get(url, headers=get_github_headers(token))
    
    if response.status_code != 200:
        log_and_print(f"...Failed to get protected branches: {response.status_code} - {response.text}", "error")
        return []
    
    branches = [branch['name'] for branch in response.json()]
    log_and_print(f"...Found {len(branches)} protected branches in {repo}: {', '.join(branches) if branches else 'none'}")
    return branches

def get_branch_protection(repo: str, branch: str, token: str) -> Optional[Dict[str, Any]]:
    """Get branch protection rules for a specific branch."""
    base_api_url = GH_SOURCE_BASE_API_URL if token == SOURCE_TOKEN else GH_TARGET_BASE_API_URL
    url = f'{base_api_url}/repos/{repo}/branches/{branch}/protection'
    headers = get_github_headers(token)
    
    response = requests.get(url, headers=headers)
    
    if response.status_code == 404:
        log_and_print(f"...No protection found for branch '{branch}' in {repo}", "warning")
        return None
    
    if response.status_code != 200:
        log_and_print(f"...Failed to get branch protection: {response.status_code} - {response.text}", "error")
        return None
    
    protection = response.json()
    log_and_print(f"...Successfully retrieved protection rules for {repo}/{branch}")
    
    # Log protection rule types that were found
    rule_types = []
    if 'required_status_checks' in protection:
        rule_types.append('status checks')
    if 'required_pull_request_reviews' in protection:
        rule_types.append('PR reviews')
    if 'restrictions' in protection:
        rule_types.append('push restrictions')
    if 'enforce_admins' in protection and protection['enforce_admins']['enabled']:
        rule_types.append('admin enforcement')
    if 'required_linear_history' in protection and protection['required_linear_history']['enabled']:
        rule_types.append('linear history')
    if 'allow_force_pushes' in protection and not protection['allow_force_pushes']['enabled']:
        rule_types.append('force push protection')
    if 'allow_deletions' in protection and not protection['allow_deletions']['enabled']:
        rule_types.append('deletion protection')
        
    log_and_print(f"...Found protection rules: {', '.join(rule_types) if rule_types else 'None'}")
    
    return protection

def set_branch_protection(repo: str, branch: str, protection_config: Dict[str, Any], token: str) -> bool:
    """Apply branch protection rules to a branch."""
    base_api_url = GH_SOURCE_BASE_API_URL if token == SOURCE_TOKEN else GH_TARGET_BASE_API_URL
    url = f'{base_api_url}/repos/{repo}/branches/{branch}/protection'
    
    # Log what we're about to apply
    log_and_print(f"...Applying protection rules to {repo}/{branch}")
    
    response = requests.put(url, headers=get_github_headers(token), json=protection_config)
    
    if response.status_code not in (200, 201):
        log_and_print(f"...Failed to set branch protection: {response.status_code} - {response.text}", "error")
        return False
    
    log_and_print(f"...Successfully applied protection rules to {repo}/{branch}", "success")
    return True

def format_branch_protection_for_update(protection_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Formats branch protection data from API response to the format accepted by the update API.
    
    GitHub's API returns branch protection settings in a format that is not directly reusable
    for setting protection on another branch. This function transforms the data accordingly.
    """
    formatted_protection = {}
    
    # Required pull request reviews
    if 'required_pull_request_reviews' in protection_data:
        pr_reviews = protection_data['required_pull_request_reviews']
        formatted_protection['required_pull_request_reviews'] = {
            'dismissal_restrictions': {},  # Default empty unless specified
            'dismiss_stale_reviews': pr_reviews.get('dismiss_stale_reviews', False),
            'require_code_owner_reviews': pr_reviews.get('require_code_owner_reviews', False),
            'required_approving_review_count': pr_reviews.get('required_approving_review_count', 1)
        }
        
        # Add dismissal restrictions if they exist
        if 'dismissal_restrictions' in pr_reviews and pr_reviews['dismissal_restrictions']:
            dismissal = {}
            if 'users' in pr_reviews['dismissal_restrictions']:
                dismissal['users'] = [u['login'] for u in pr_reviews['dismissal_restrictions'].get('users', [])]
            if 'teams' in pr_reviews['dismissal_restrictions']:
                dismissal['teams'] = [t['slug'] for t in pr_reviews['dismissal_restrictions'].get('teams', [])]
            
            if dismissal:
                formatted_protection['required_pull_request_reviews']['dismissal_restrictions'] = dismissal
    
    # Required status checks
    if 'required_status_checks' in protection_data:
        status_checks = protection_data['required_status_checks']
        formatted_protection['required_status_checks'] = {
            'strict': status_checks.get('strict', False),
            'contexts': status_checks.get('contexts', [])
        }
    else:
        # API requires this field even if just set to null
        formatted_protection['required_status_checks'] = None
    
    # Enforce admins
    if 'enforce_admins' in protection_data:
        formatted_protection['enforce_admins'] = protection_data['enforce_admins'].get('enabled', False)
    
    # Restrictions (who can push)
    if 'restrictions' in protection_data and protection_data['restrictions']:
        restrictions = {}
        if 'users' in protection_data['restrictions']:
            restrictions['users'] = [u['login'] for u in protection_data['restrictions'].get('users', [])]
        if 'teams' in protection_data['restrictions']:
            restrictions['teams'] = [t['slug'] for t in protection_data['restrictions'].get('teams', [])]
        if 'apps' in protection_data['restrictions']:
            restrictions['apps'] = [a['slug'] for a in protection_data['restrictions'].get('apps', [])]
        
        formatted_protection['restrictions'] = restrictions
    else:
        # API requires this field even if just set to null
        formatted_protection['restrictions'] = None
    
    # Additional protection settings
    if 'required_linear_history' in protection_data:
        formatted_protection['required_linear_history'] = protection_data['required_linear_history'].get('enabled', False)
    
    if 'allow_force_pushes' in protection_data:
        formatted_protection['allow_force_pushes'] = protection_data['allow_force_pushes'].get('enabled', False)
    
    if 'allow_deletions' in protection_data:
        formatted_protection['allow_deletions'] = protection_data['allow_deletions'].get('enabled', False)
    
    if 'block_creations' in protection_data:
        formatted_protection['block_creations'] = protection_data['block_creations'].get('enabled', False)
    
    if 'required_conversation_resolution' in protection_data:
        formatted_protection['required_conversation_resolution'] = protection_data['required_conversation_resolution'].get('enabled', False)
    
    if 'required_signatures' in protection_data:
        formatted_protection['required_signatures'] = protection_data['required_signatures'].get('enabled', False)
    
    log_and_print(f"...Formatted protection data for API compatibility")
    return formatted_protection

def migrate_branch_protection(source_repo: str, target_repo: str, branch: str, token: str, force: bool = False) -> str:
    """Migrate branch protection rules from source to target repository for a specific branch.
    
    Returns:
        str: Status of migration - 'success', 'skipped', or 'failed'
    """
    log_and_print(f"...Migrating protection for branch '{branch}'")
    
    # Check if branch exists in target repository
    branch_url = f'{GH_TARGET_BASE_API_URL}/repos/{target_repo}/branches/{branch}'
    branch_response = requests.get(branch_url, headers=get_github_headers(token))
    
    if branch_response.status_code != 200:
        log_and_print(f"...Branch '{branch}' does not exist in target repository. Skipping.", "warning")
        return 'skipped'
    
    # Check if branch already has protection in target
    protection_url = f'{GH_TARGET_BASE_API_URL}/repos/{target_repo}/branches/{branch}/protection'
    protection_response = requests.get(protection_url, headers=get_github_headers(token))
    
    if protection_response.status_code == 200 and not force:
        log_and_print(f"...Branch '{branch}' already has protection rules in target repository. Use --force to overwrite.", "warning")
        return 'skipped'
    
    # Get protection rules from source repository
    source_protection = get_branch_protection(source_repo, branch, SOURCE_TOKEN)
    if not source_protection:
        # If the branch is reported as protected but doesn't have protection rules,
        # treat this as a skipped case rather than a failure
        log_and_print(f"...No actual protection rules found for '{branch}' in source repo (marked as protected but no rules).", "warning")
        return 'skipped'
    
    # Format protection rules for API compatibility
    formatted_protection = format_branch_protection_for_update(source_protection)
    
    # Apply protection rules to target repository
    success = set_branch_protection(target_repo, branch, formatted_protection, token)
    return 'success' if success else 'failed'

def write_migration_summary(migration_summary_file_path, source_github_repo_name, target_github_repo_name, 
                           total_branches, migrated_branches, failed_branches, skipped_branches=0):
    """Write migration summary to a CSV file."""
    file_exists = os.path.isfile(migration_summary_file_path)

    with open(migration_summary_file_path, mode='a', newline='') as csv_file:
        fieldnames = ['source_github_repo_name', 'target_github_repo_name', 'total_branches', 
                     'migrated_branches', 'failed_branches', 'skipped_branches', 'migration_status']
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)

        if not file_exists:
            writer.writeheader()

        # Only consider non-skipped branches for status calculation
        actual_total = total_branches - skipped_branches
        actual_migrated = migrated_branches
        
        if actual_total > 0:
            migration_status = "success" if failed_branches == 0 else "partial" if migrated_branches > 0 else "failed"
        else:
            migration_status = "skipped" if skipped_branches == total_branches else "failed"
        
        writer.writerow({
            'source_github_repo_name': source_github_repo_name,
            'target_github_repo_name': target_github_repo_name,
            'total_branches': total_branches,
            'migrated_branches': migrated_branches,
            'failed_branches': failed_branches,
            'skipped_branches': skipped_branches,
            'migration_status': migration_status
        })

def parse_arguments():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(description='Migrate branch protection rules between GitHub repositories')
    parser.add_argument('-r', '--repo_file', type=str, required=True, help="Path to the file containing repository mappings")
    parser.add_argument('-o', '--output_folder', type=str, default='./output', help="Path to the folder where logs will be saved")
    parser.add_argument('-st', '--source_token_env', type=str, required=True, help="Environment variable name for Source GitHub token")
    parser.add_argument('-dt', '--target_token_env', type=str, required=True, help="Environment variable name for Target GitHub token")
    parser.add_argument('-sc', '--source_cert_path', type=str, help="Path/location with filename of the Source GHES Certificate")
    parser.add_argument('-tc', '--target_cert_path', type=str, help="Path/location with filename of the Target GHEC Certificate")
    parser.add_argument('-f', '--force', action='store_true', help="Force overwrite of existing branch protection rules")
    parser.add_argument('-b', '--branches', nargs='+', help='Specific branches to migrate (defaults to all protected branches)')
    parser.add_argument('-v', '--verbose', action='store_true', help='Enable verbose logging')
    
    return parser.parse_args()

def print_migration_header(repo_name, phase="...Starting Migration...", total_length=100, counter=None):
    """Prints a formatted header for migration operations.
    
    Args:
        repo_name: The repository name being processed
        phase: The current phase of migration
        total_length: The total length of the separator line
        counter: Optional counter to display progress
    """
    counter_display = f"({counter})" if counter is not None else ""
    repo_display = f" {counter_display} ...{phase} for [{repo_name}] ... "
    num_equals = total_length - len(repo_display)
    left_equals = num_equals // 2
    right_equals = num_equals - left_equals
    log_and_print(f"\n{'=' * left_equals}{repo_display}{'=' * right_equals}\n")

def main():
    """Main function to orchestrate the branch protection migration process."""
    args = parse_arguments()
    
    # Setup global variables
    global SOURCE_TOKEN, TARGET_TOKEN, SOURCE_VERIFY_SSL, TARGET_VERIFY_SSL
    
    # Get the migration input filename from the argument
    input_file_path = args.repo_file
    output_log_folder = args.output_folder
    force_overwrite = args.force
    
    # Extract the base filename without the extension
    base_filename = os.path.splitext(os.path.basename(input_file_path))[0]
    
    # Migration summary details file 
    migration_summary_file_path = f"{output_log_folder}/BRANCH_PROTECTION_STATUS_{base_filename}_{datetime.datetime.now().strftime('%d%b%Y_%H%M')}.csv"
    
    # Extract the directory part of the path
    summary_file_directory = os.path.dirname(migration_summary_file_path)
    
    # Check if the directory exists, and if not, create it
    if not os.path.exists(summary_file_directory):
        os.makedirs(summary_file_directory)
    
    # Check if the file already exists, and if so, delete it
    if os.path.exists(migration_summary_file_path):
        os.remove(migration_summary_file_path)
    
    # Retrieve GitHub tokens from the specified environment variables
    SOURCE_TOKEN = os.getenv(args.source_token_env)
    if not SOURCE_TOKEN:
        log_and_print(f"Environment variable '{args.source_token_env}' not set or empty", "error")
        sys.exit(1)
    
    TARGET_TOKEN = os.getenv(args.target_token_env)
    if not TARGET_TOKEN:
        log_and_print(f"Environment variable '{args.target_token_env}' not set or empty", "error")
        sys.exit(1)
    
    # Set SSL verification based on certificate paths
    SOURCE_VERIFY_SSL = args.source_cert_path if args.source_cert_path else False
    TARGET_VERIFY_SSL = args.target_cert_path if args.target_cert_path else False
    
    # Log file name 
    migration_log_file = f"{output_log_folder}/BRANCH_PROTECTION_LOG_{base_filename}_{datetime.datetime.now().strftime('%d%b%Y_%H%M')}.log"
    
    # Extract the directory part of the path
    log_directory = os.path.dirname(migration_log_file)
    
    # Check if the directory exists, and if not, create it
    if not os.path.exists(log_directory):
        os.makedirs(log_directory)
    
    # Set up the logger
    logging.basicConfig(
        filename=migration_log_file,
        level=logging.INFO if not args.verbose else logging.DEBUG,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )
    
    log_and_print(f"...Branch protection migration repositories input file path = {input_file_path}")
    log_and_print(f"...Output log file path = {migration_log_file}")
    
    # Read repository mappings from the input file
    repo_mappings = load_repositories_from_file(input_file_path, INPUT_FILE_DELIMITER)
    
    if not repo_mappings:
        log_and_print(f"*** No repositories found in the input file {input_file_path}.", "error")
        return
    
    try:
        # Suppress all warnings during GitHub client initialization
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            gh_source = Github(base_url=f"{GH_SOURCE_BASE_API_URL}", auth=Auth.Token(str(SOURCE_TOKEN)), verify=SOURCE_VERIFY_SSL)
            gh_target = Github(base_url=f"{GH_TARGET_BASE_API_URL}", auth=Auth.Token(str(TARGET_TOKEN)), verify=TARGET_VERIFY_SSL)
    except Exception as e:
        log_and_print(f"Error initializing GitHub clients: {str(e)}", "error")
        sys.exit(1)
    
    count = 1
    for source_org_repo_name, target_org_repo_name in repo_mappings:
        print_migration_header(source_org_repo_name, phase="Starting branch protection migration", counter=count)
        
        try:
            # Get branches to migrate
            if args.branches:
                branches = args.branches
                log_and_print(f"...Using specified branches: {', '.join(branches)}")
            else:
                branches = get_protected_branches(source_org_repo_name, SOURCE_TOKEN)
                if not branches:
                    log_and_print(f"...No protected branches found in repository {source_org_repo_name}", "warning")
                    continue
            
            # Track migration statistics
            total_branches = len(branches)
            migrated_branches = 0
            failed_branches = 0
            skipped_branches = 0
            
            # Migrate each branch
            for branch in branches:
                status = migrate_branch_protection(source_org_repo_name, target_org_repo_name, branch, TARGET_TOKEN, force_overwrite)
                if status == 'success':
                    migrated_branches += 1
                elif status == 'skipped':
                    skipped_branches += 1
                else:
                    failed_branches += 1
            
            # Write migration summary
            write_migration_summary(
                migration_summary_file_path,
                source_org_repo_name,
                target_org_repo_name,
                total_branches,
                migrated_branches,
                failed_branches,
                skipped_branches
            )
            
            log_and_print(f"... END ({count})...Branch protection migration completed for source repo '{source_org_repo_name}' to Target repo '{target_org_repo_name}' ...","success")
            log_and_print(f"...Total branches: {total_branches}, Migrated: {migrated_branches}, Failed: {failed_branches}, Skipped: {skipped_branches}","success")
            
        except Exception as e:
            log_and_print(f"...Error during branch protection migration for {source_org_repo_name}: {str(e)}", "error")
            write_migration_summary(
                migration_summary_file_path,
                source_org_repo_name,
                target_org_repo_name,
                0, 0, 0
            )
        
        count += 1
        log_and_print(f"..........................................................................................................")
    
    log_and_print("*****************... Branch Protection Migration Process Completed... Review Status & log file... *****************")

if __name__ == "__main__":
    main()
