import os
import csv
import time
import datetime
import argparse
import logging
import warnings
import urllib3
import requests
from urllib3.exceptions import InsecureRequestWarning
from github import Github
from github import Auth
from github.GithubException import GithubException

# Global variables for tokens
SOURCE_TOKEN = None
TARGET_TOKEN = None

# Global variables for SSL verification
SOURCE_VERIFY_SSL = False
TARGET_VERIFY_SSL = False

# Global variables for API URLs
GH_SOURCE_BASE_API_URL = "https://api.github.com"
GH_TARGET_BASE_API_URL = "https://api.github.com"

# Repository input file delimiter
INPUT_FILE_DELIMITER = "::"

# Disable InsecureRequestWarning messages
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
# Suppress all warnings
warnings.filterwarnings("ignore", category=urllib3.exceptions.InsecureRequestWarning)
# Suppress all warnings from requests package
requests.packages.urllib3.disable_warnings(requests.packages.urllib3.exceptions.InsecureRequestWarning)

def print_migration_header(repo_name, phase="Starting Issues Migration", counter=None):
    """Prints a visually distinct header for repository issues migration steps.
    
    Args:
        repo_name: The name of the repository
        phase: The current migration phase
        counter: Optional counter to display
    """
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
    
    # Get the current datetime with seconds
    log_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M%S')
    
    # Log the message to the file based on the log level
    if log_level == 'error':
        logging.error(f": {message}")
        print(f"{RED}{log_datetime}: {message} {RESET}") # Print with red color
    elif log_level == 'success':
        logging.info(f": {message}")
        print(f"{GREEN}{log_datetime}: {message} {RESET}") # Print with green color
    elif log_level == 'warning':
        logging.warning(f": {message}")
        print(f"{YELLOW}{log_datetime}: {message} {RESET}") # Print with yellow color
    else:
        logging.info(f": {message}")
        print(f"{log_datetime}: {message}") # Print with no color

def load_repositories_from_file(repo_file_path, delimiter="::"):
    """Load repository mappings from a file.
    
    Args:
        repo_file_path: Path to the repository mapping file
        delimiter: Delimiter used in the file (default: '::')
        
    Returns:
        A list of (source_repo, target_repo) tuples
    """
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

def extract_org_and_repo(repo_str):
    """Extract organization and repository name from a full repository name.
    
    Args:
        repo_str: Repository name in format 'org/repo'
        
    Returns:
        Tuple of (org_name, repo_name)
        
    Raises:
        ValueError: If repository format is invalid
    """
    parts = repo_str.split('/')
    if len(parts) != 2:
        raise ValueError(f"Invalid repository format: {repo_str}. Expected format: 'org/repo'")
    return parts[0], parts[1]

def write_migration_summary(file_path, source_repo, target_repo, total_issues, migrated_issues, 
                           failed_issues, labels_status, comments_status, assignees_status):
    """Write migration summary to CSV file."""
    file_exists = os.path.isfile(file_path)

    with open(file_path, mode='a', newline='') as csv_file:
        fieldnames = ['source_github_repo', 'target_github_repo', 'total_issues', 
                     'migrated_issues', 'failed_issues', 'labels_status', 
                     'comments_status', 'assignees_status']
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)

        if not file_exists:
            writer.writeheader()

        writer.writerow({
            'source_github_repo': source_repo,
            'target_github_repo': target_repo,
            'total_issues': total_issues,
            'migrated_issues': migrated_issues,
            'failed_issues': failed_issues,
            'labels_status': labels_status,
            'comments_status': comments_status,
            'assignees_status': assignees_status
        })

def create_labels_if_not_exist(target_repo, labels):
    """Create labels in target repository if they don't exist."""
    existing_labels = {label.name: label.color for label in target_repo.get_labels()}
    created_labels = []
    
    for label in labels:
        if label.name not in existing_labels:
            try:
                target_repo.create_label(name=label.name, color=label.color)
                created_labels.append(label.name)
                log_and_print(f"...Created label: {label.name} with color: #{label.color}")
            except Exception as e:
                log_and_print(f"...Error creating label {label.name}: {e}", "error")
    
    return created_labels

def migrate_issue_labels(source_issue, target_issue, target_repo):
    """Migrate issue labels from source to target."""
    try:
        # Get all labels from source issue
        source_labels = list(source_issue.labels)
        
        # Create labels in target repo if they don't exist
        create_labels_if_not_exist(target_repo, source_labels)
        
        # Apply labels to target issue
        label_names = [label.name for label in source_labels]
        if label_names:
            target_issue.set_labels(*label_names)
            log_and_print(f"...Applied labels to issue #{target_issue.number}: {', '.join(label_names)}")
            return "success"
        return "no_labels"
    except Exception as e:
        log_and_print(f"...Error applying labels to issue #{target_issue.number}: {e}", "error")
        return "failed"

def migrate_issue_comments(source_issue, target_issue):
    """Migrate comments from source issue to target issue."""
    try:
        comments = list(source_issue.get_comments())
        migrated = 0
        
        for comment in comments:
            try:
                # Format the comment body to include original author and date
                comment_body = f"**Original comment by @{comment.user.login} on {comment.created_at.strftime('%Y-%m-%d %H:%M:%S')}**\n\n{comment.body}"
                target_issue.create_comment(comment_body)
                migrated += 1
            except Exception as e:
                log_and_print(f"...Error migrating comment in issue #{source_issue.number}: {e}", "error")
        
        if comments and migrated == len(comments):
            return "success"
        elif not comments:
            return "no_comments"
        else:
            return f"partial_{migrated}/{len(comments)}"
    except Exception as e:
        log_and_print(f"...Error migrating comments for issue #{source_issue.number}: {e}", "error")
        return "failed"

def migrate_issue_assignees(source_issue, target_issue, target_repo):
    """Attempt to migrate assignees from source to target issue."""
    try:
        # Get assignees from source issue
        assignees = [assignee.login for assignee in source_issue.assignees]
        
        if not assignees:
            return "no_assignees"
        
        # Note: This needs to be adapted as GitHub usernames might differ between environments
        assignee_note = f"**Original assignees: {', '.join(['@' + a for a in assignees])}**\n\n"
        
        # Update the issue body to include original assignees
        updated_body = assignee_note + (target_issue.body or "")
        target_issue.edit(body=updated_body)
        
        # We're not actually assigning as usernames may differ between environments
        return "noted_in_body"
    except Exception as e:
        log_and_print(f"...Error handling assignees for issue #{source_issue.number}: {e}", "error")
        return "failed"

def migrate_issues(gh_source, gh_target, source_repo_name, target_repo_name, options=None):
    """Migrate issues from source repository to target repository.
    
    Args:
        gh_source: Source GitHub client
        gh_target: Target GitHub client
        source_repo_name: Source repository name
        target_repo_name: Target repository name
        options: Dictionary of migration options
        
    Returns:
        Tuple of (total_issues, migrated_issues, failed_issues, labels_status, comments_status, assignees_status)
    """
    # Initialize options if not provided
    if options is None:
        options = {}
        
    force = options.get('force', False)
    
    log_and_print(f"...Starting issues migration from {source_repo_name} to {target_repo_name}")
    
    try:
        # Get source and target repository objects
        source_repo = gh_source.get_repo(source_repo_name)
        target_repo = gh_target.get_repo(target_repo_name)
        
        # Get all issues from source repository (includes both open and closed)
        source_issues = list(source_repo.get_issues(state="all"))
        
        # Filter out pull requests (in the GitHub API, PRs have a non-None pull_request attribute)
        source_issues = [issue for issue in source_issues if not issue.pull_request]
        total_issues = len(source_issues)
        
        if total_issues == 0:
            log_and_print(f"...No issues found in source repository {source_repo_name}")
            return 0, 0, 0, "no_issues", "no_issues", "no_issues"
        
        log_and_print(f"...Found {total_issues} issues (excluding PRs) in source repository {source_repo_name}")
        
        # Get existing issues from target repository to check for duplicates
        existing_issues = list(target_repo.get_issues(state="all"))
        existing_issue_titles = {issue.title.strip(): issue for issue in existing_issues}
        
        migrated_count = 0
        skipped_count = 0
        updated_count = 0
        failed_count = 0
        labels_status = "mixed"
        comments_status = "mixed"
        assignees_status = "mixed"
        
        for issue in source_issues:
            try:
                # Check if issue with the same title already exists
                existing_issue = None
                if issue.title.strip() in existing_issue_titles:
                    existing_issue = existing_issue_titles[issue.title.strip()]
                    
                    if not force:
                        log_and_print(f"...Skipping issue '{issue.title}' - already exists as #{existing_issue.number} in target repository", "warning")
                        skipped_count += 1
                        continue
                    else:
                        log_and_print(f"...Updating existing issue #{existing_issue.number}: '{issue.title}' (force flag enabled)", "warning")
                
                # Format issue body to include original information
                issue_body = f"**Original issue #{issue.number} by @{issue.user.login} on {issue.created_at.strftime('%Y-%m-%d %H:%M:%S')}**\n\n{issue.body or ''}"
                
                if existing_issue and force:
                    # Update existing issue
                    existing_issue.edit(body=issue_body)
                    target_issue = existing_issue
                    updated_count += 1
                else:
                    # Create a new issue
                    target_issue = target_repo.create_issue(
                        title=issue.title,
                        body=issue_body
                    )
                    log_and_print(f"...Created issue #{target_issue.number} in target repository {target_repo_name}")
                
                # Migrate labels
                label_status = migrate_issue_labels(issue, target_issue, target_repo)
                
                # Migrate comments
                comment_status = migrate_issue_comments(issue, target_issue)
                
                # Handle assignees
                assignee_status = migrate_issue_assignees(issue, target_issue, target_repo)
                
                # Close issue if original was closed
                if issue.state == "closed":
                    target_issue.edit(state="closed")
                    log_and_print(f"...Closed issue #{target_issue.number} to match original state")
                elif issue.state == "open" and target_issue.state == "closed" and force:
                    # Reopen the issue if the source is open and target was closed
                    target_issue.edit(state="open")
                    log_and_print(f"...Reopened issue #{target_issue.number} to match original state")
                
                if not existing_issue or not force:
                    migrated_count += 1
            except Exception as e:
                log_and_print(f"...Error migrating issue #{issue.number}: {e}", "error")
                failed_count += 1
        
        # Final summary
        log_and_print(f"...Issues migration summary for {source_repo_name} -> {target_repo_name}:")
        log_and_print(f"...Total issues: {total_issues}")
        log_and_print(f"...Successfully migrated: {migrated_count}")
        if updated_count > 0:
            log_and_print(f"...Updated (with --force): {updated_count}", "warning")
        if skipped_count > 0:
            log_and_print(f"...Skipped (already exist): {skipped_count}", "warning")
        if failed_count > 0:
            log_and_print(f"...Failed to migrate: {failed_count}", "error")
        
        return total_issues, migrated_count, failed_count, labels_status, comments_status, assignees_status
    
    except Exception as e:
        log_and_print(f"...Error during migration from {source_repo_name} to {target_repo_name}: {e}", "error")
        return 0, 0, 0, "failed", "failed", "failed"

def main():
    """Main function to orchestrate the issues migration process."""
    # Setup argument parser for command-line flags
    parser = argparse.ArgumentParser(description="Process GitHub issues migration between repositories")
    parser.add_argument('-r', '--repo_file', type=str, required=True, help="Path to the CSV file containing list of repositories")
    parser.add_argument('-o', '--output_folder', type=str, default='./output', help="Path to the folder where the migration summary will be saved (default: './output').")
    parser.add_argument('-st', '--source_token_env', type=str, required=True, help="Environment variable name for Source GitHub personal access token")
    parser.add_argument('-dt', '--target_token_env', type=str, required=True, help="Environment variable name for Destination GitHub personal access token")
    parser.add_argument('-sc', '--source_cert_path', type=str, help="Path/location with filename of the Source GHES Certificate")
    parser.add_argument('-tc', '--target_cert_path', type=str, help="Path/location with filename of the Target GHEC Certificate")
    parser.add_argument('-d', '--delimiter', type=str, default='::', help="Delimiter used in the input file (default: '::')")
    parser.add_argument('--force', action='store_true', help="Force update of existing issues in the target repository")
    args = parser.parse_args()
    
    # Get the migration input filename from the argument
    input_file_path = args.repo_file
    output_log_folder = args.output_folder
    input_file_delimiter = args.delimiter
    
    # Extract the base filename without the extension
    base_filename = os.path.splitext(os.path.basename(input_file_path))[0]
    
    # Generate current datetime for filenames
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')
    
    # Migration summary details file
    migration_summary_file_path = f"{output_log_folder}/ISSUES_STATUS_{base_filename}_{current_datetime}.csv"
    
    # Extract the directory part of the path
    summary_file_directory = os.path.dirname(migration_summary_file_path)
    
    # Check if the directory exists, and if not, create it
    if not os.path.exists(summary_file_directory):
        os.makedirs(summary_file_directory)
    
    # Check if the file already exists, and if so, delete it
    if os.path.exists(migration_summary_file_path):
        os.remove(migration_summary_file_path)
    
    # Retrieve GitHub tokens from the specified environment variables
    # and set them as global variables
    global SOURCE_TOKEN, TARGET_TOKEN
    SOURCE_TOKEN = os.getenv(args.source_token_env)
    if not SOURCE_TOKEN:
        raise ValueError(f"Environment variable '{args.source_token_env}' not set or empty")
    
    TARGET_TOKEN = os.getenv(args.target_token_env)
    if not TARGET_TOKEN:
        raise ValueError(f"Environment variable '{args.target_token_env}' not set or empty")
    
    # Set SSL verification based on certificate paths
    global SOURCE_VERIFY_SSL, TARGET_VERIFY_SSL
    SOURCE_VERIFY_SSL = args.source_cert_path if args.source_cert_path else False
    TARGET_VERIFY_SSL = args.target_cert_path if args.target_cert_path else False
    
    try:
        # Suppress all warnings during GitHub client initialization
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            gh_source = Github(base_url=f"{GH_SOURCE_BASE_API_URL}", auth=Auth.Token(str(SOURCE_TOKEN)), verify=SOURCE_VERIFY_SSL)
            gh_target = Github(base_url=f"{GH_TARGET_BASE_API_URL}", auth=Auth.Token(str(TARGET_TOKEN)), verify=TARGET_VERIFY_SSL)
    except Exception as e:
        log_and_print(f"Error initializing GitHub clients: {str(e)}", "error")
        raise
    
    # Log file name 
    migration_log_file = f"{output_log_folder}/ISSUES_LOG_{base_filename}_{current_datetime}.log"
    
    # Extract the directory part of the path
    log_directory = os.path.dirname(migration_log_file)
    
    # Check if the directory exists, and if not, create it
    if not os.path.exists(log_directory):
        os.makedirs(log_directory)
    
    # Set up the logger
    logging.basicConfig(
        filename=migration_log_file,
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )
    
    log_and_print(f"...Issues migration repositories input file path = {input_file_path}")
    
    # Read repository mappings from the input file
    repo_mappings = load_repositories_from_file(input_file_path, input_file_delimiter)
    
    if not repo_mappings:
        log_and_print(f"*** No repositories found in the input file {input_file_path}.", "error")
        return
    
    count = 1
    for repo_pair in repo_mappings:
        print_migration_header(repo_pair[0], phase="Starting Issues Migration", counter=count)
        
        try:
            # Create options dictionary
            options = {
                'force': args.force
            }
            
            # Migrate issues from source to target repository
            total_issues, migrated_issues, failed_issues, labels_status, comments_status, assignees_status = \
                migrate_issues(gh_source, gh_target, repo_pair[0], repo_pair[1], options)
            
            # Write migration summary
            write_migration_summary(
                migration_summary_file_path,
                repo_pair[0],
                repo_pair[1],
                total_issues,
                migrated_issues,
                failed_issues,
                labels_status,
                comments_status,
                assignees_status
            )
            
            log_and_print(f"... END ({count})...Issues migration completed for source repo '{repo_pair[0]}' to Target repo '{repo_pair[1]}' ...")
        except Exception as e:
            log_and_print(f"...Error while processing repository pair '{repo_pair[0]}' to '{repo_pair[1]}': {e}...", "error")
        
        count += 1
        log_and_print(f"..........................................................................................................")
    
    log_and_print("*****************... Issues Migration Process Completed... Review Status & log file... *****************", "success")

if __name__ == "__main__":
    main()
