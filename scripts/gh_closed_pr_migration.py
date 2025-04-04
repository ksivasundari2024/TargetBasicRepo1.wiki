#!/usr/bin/env python3

import os
import sys
import logging
import argparse
import datetime
import time
import warnings
import urllib3
import requests
from pathlib import Path
import csv
from github import Github
from github import Auth
from github.GithubException import GithubException
from urllib3.exceptions import InsecureRequestWarning

# Current datetime for logging
CURRENT_DATETIME = datetime.datetime.now().strftime('%d%b%Y_%H%M%S')

# ANSI color codes for terminal output
RED = '\033[31m'
GREEN = '\033[32m'
YELLOW = '\033[33m'
BLUE = '\033[94m'
CYAN = '\033[96m'
MAGENTA = '\033[95m'
RESET = '\033[0m'
BOLD = '\033[1m'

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

def log_and_print(message, log_level='info'):
    """Log and print messages with formatting based on log level.
    
    Args:
        message: The message to log and print
        log_level: The log level ('info', 'error', 'success', 'warning')
    """
    # Get the current datetime with seconds
    log_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M%S')
    
    # Log the message to the file based on the log level
    if log_level.lower() == 'error':
        logging.error(f": {message}")
        print(f"{RED}{log_datetime}: ERROR: {message}{RESET}")
    elif log_level.lower() == 'success':
        logging.info(f": {message}")
        print(f"{GREEN}{log_datetime}: SUCCESS: {message}{RESET}")
    elif log_level.lower() == 'warning':
        logging.warning(f": {message}")
        print(f"{YELLOW}{log_datetime}: WARNING: {message}{RESET}")
    else:
        logging.info(f": {message}")
        print(f"{log_datetime}: INFO: {message}")

def print_migration_header(repo_name, phase="Starting Migration", counter=None):
    """Prints a visually distinct header for repository migration steps."""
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

def load_repositories_from_file(repo_file_path, delimiter="::"):
    """Load repository mappings from a file.
    
    Expected format:
    source_repo::target_repo
    
    Args:
        repo_file_path: Path to the repository mapping file
        delimiter: Delimiter used in the file (default '::')
        
    Returns:
        List of tuples containing (source_repo, target_repo)
    """
    repos = []
    try:
        with open(repo_file_path, 'r', encoding='utf-8-sig') as f:
            if repo_file_path.lower().endswith('.csv'):
                reader = csv.reader(f)
                for row in reader:
                    if row and not row[0].startswith('#'):
                        repos.append((row[0].strip(), row[1].strip()))
            else:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#'):
                        source_repo, target_repo = map(str.strip, line.split(delimiter))
                        repos.append((source_repo, target_repo))
        
        log_and_print(f"Successfully loaded {len(repos)} repository mappings:")
        return repos
    except Exception as e:
        log_and_print(f"Error loading repository mappings: {str(e)}", 'error')
        raise

def create_github_client(base_url, token, verify=True):
    """Create a GitHub client with certificate validation.
    
    Args:
        base_url: GitHub API base URL
        token: GitHub personal access token
        verify: SSL verification setting (True, False, or path to cert)
        
    Returns:
        Github client object
    """
    try:
        github_client = Github(base_url=base_url, auth=Auth.Token(str(token)), verify=verify)
        return github_client
    except Exception as e:
        log_and_print(f"Error creating GitHub client: {str(e)}", 'error')
        raise

def create_branch_if_missing(target_repo, branch_name, base_branch="main"):
    """Create a branch in target repo if it doesn't exist
    
    Args:
        target_repo: Target repository object
        branch_name: Name of the branch to create
        base_branch: Name of the base branch to create from
        
    Returns:
        True if branch exists or was created, False otherwise
    """
    try:
        target_repo.get_branch(branch_name)
        return True  # Branch exists
    except GithubException:
        try:
            # Get the SHA of the base branch
            base_branch_ref = target_repo.get_branch(base_branch)
            base_ref = base_branch_ref.commit.sha
            
            # Create the new branch
            target_repo.create_git_ref(f"refs/heads/{branch_name}", base_ref)
            log_and_print(f"Created missing branch '{branch_name}' in target repository", 'success')
            
            # Create a placeholder file to ensure there's at least one difference
            try:
                # Create a placeholder commit on the new branch
                placeholder_content = f"# Placeholder file\nThis file was created to ensure the branch has at least one unique commit.\nCreated during closed PR migration."
                placeholder_path = f"placeholder-{datetime.datetime.now().strftime('%Y%m%d%H%M%S')}.md"
                
                # Create the file in the new branch
                target_repo.create_file(
                    path=placeholder_path,
                    message=f"Add placeholder for migrated PR",
                    content=placeholder_content,
                    branch=branch_name
                )
                log_and_print(f"Added placeholder commit to branch '{branch_name}'", 'success')
            except Exception as e:
                log_and_print(f"Warning: Failed to create placeholder commit: {str(e)}", 'warning')
                # Continue anyway, as the branch was created successfully
            
            return True
        except Exception as e:
            log_and_print(f"Failed to create branch '{branch_name}': {str(e)}", 'error')
            return False

def migrate_milestone_for_pr(source_pr, target_pr, target_repo, options):
    """Migrate milestone from source PR to target PR if present.
    
    Args:
        source_pr: Source PR object
        target_pr: Target PR object
        target_repo: Target repository object
        options: Migration options dictionary
    """
    if options.get('migrate_milestones', True):
        try:
            log_and_print(f"Checking for milestone on PR #{source_pr.number}")
            if source_pr.milestone:
                log_and_print(f"Found milestone: {source_pr.milestone.title} (state: {source_pr.milestone.state})")
                
                # Try to find matching milestone in target repo
                target_milestone = None
                for milestone in target_repo.get_milestones(state='all'):
                    if milestone.title == source_pr.milestone.title:
                        target_milestone = milestone
                        log_and_print(f"Found existing milestone '{milestone.title}' in target repo")
                        break
                
                # Create milestone if it doesn't exist and creation is enabled
                if not target_milestone:
                    log_and_print(f"Milestone '{source_pr.milestone.title}' not found in target repo and creation is disabled", 'warning')
                
                # Apply milestone to PR
                if target_milestone:
                    try:
                        target_pr.edit(milestone=target_milestone)
                        log_and_print(f"Applied milestone '{target_milestone.title}' to PR #{target_pr.number}", 'success')
                    except Exception as e:
                        log_and_print(f"Failed to apply milestone to PR: {str(e)}", 'error')
        except Exception as e:
            log_and_print(f"Error migrating milestone: {str(e)}", 'error')
    else:
        log_and_print(f"Milestone migration disabled by options", 'warning')

def migrate_closed_pull_requests(source_repo_path, target_repo_path, source_client, target_client, options):
    """Migrate closed pull requests from source repository to target repository.
    
    Args:
        source_repo_path: Source repository path (org/repo)
        target_repo_path: Target repository path (org/repo)
        source_client: Source GitHub client
        target_client: Target GitHub client
        options: Migration options dictionary
    """
    try:
        source_repo = source_client.get_repo(source_repo_path)
        target_repo = target_client.get_repo(target_repo_path)
        
        # Get only closed pull requests from the source repository
        pull_requests = source_repo.get_pulls(state="closed")
        log_and_print(f"Found {pull_requests.totalCount} closed pull requests to migrate from {source_repo_path}")
        
        # Initialize counters
        migration_count = 0
        already_exists_count = 0
        error_count = 0
        
        # Process each PR
        for pr in pull_requests:
            try:
                log_and_print(f"Processing PR #{pr.number}: {pr.title}")
                
                # Check if PR already exists in target by title (basic check)
                existing_prs = list(target_repo.get_pulls(state='all', head=f"{target_repo.owner.login}:{pr.head.ref}", base=pr.base.ref))
                existing_pr = None
                
                for epr in existing_prs:
                    if epr.title == pr.title:
                        existing_pr = epr
                        break
                
                if existing_pr and not options.get('force', False):
                    log_and_print(f"PR with title '{pr.title}' and same head/base already exists in target repository - skipping", 'warning')
                    already_exists_count += 1
                    continue
                elif existing_pr and options.get('force', False):
                    log_and_print(f"PR with title '{pr.title}' already exists - updating due to force flag", 'info')
                    new_pr = existing_pr  # Use existing PR for updates
                    
                    # Process milestone for existing PR when force is enabled
                    migrate_milestone_for_pr(pr, new_pr, target_repo, options)
                    
                    # Count this as an existing PR that was updated
                    already_exists_count += 1
                else:
                    # Create PR in target repository
                    # Note: This assumes branches with same names exist in target repo
                    try:
                        # Check if source branch exists
                        try:
                            target_repo.get_branch(pr.head.ref)
                        except GithubException:
                            if options.get('create_missing_branches', False):
                                if not create_branch_if_missing(target_repo, pr.head.ref, pr.base.ref):
                                    log_and_print(f"Source branch {pr.head.ref} could not be created in target repository", 'error')
                                    error_count += 1
                                    continue
                            else:
                                log_and_print(f"Source branch {pr.head.ref} does not exist in target repository", 'error')
                                error_count += 1
                                continue
                        
                        # Check if target branch exists
                        try:
                            target_repo.get_branch(pr.base.ref)
                        except GithubException:
                            log_and_print(f"Target branch {pr.base.ref} does not exist in target repository", 'error')
                            error_count += 1
                            continue
                        
                        # Prepare PR body with migration notice
                        migration_notice = (
                            f"*This pull request was migrated from {source_repo_path}#{pr.number}.*\n\n"
                            f"*Original PR created by: {pr.user.login} on {pr.created_at.strftime('%Y-%m-%d')}*\n\n"
                            f"*Original PR state: {pr.state} {'(Merged)' if pr.merged else ''}*\n\n"
                            f"---\n\n"
                        )
                        
                        new_body = migration_notice + (pr.body or "")
                        
                        # Create the PR
                        new_pr = target_repo.create_pull(
                            title=pr.title,
                            body=new_body,
                            head=pr.head.ref,
                            base=pr.base.ref,
                            draft=pr.draft,
                            maintainer_can_modify=True
                        )
                        
                        log_and_print(f"Created PR #{new_pr.number}: {new_pr.title} ({pr.head.ref} → {pr.base.ref})", 'success')
                        
                        # Always close the PR since we're only migrating closed PRs
                        if pr.merged:
                            # Add a merged label
                            try:
                                try:
                                    merged_label = target_repo.get_label("merged")
                                except GithubException:
                                    merged_label = target_repo.create_label(
                                        name="merged",
                                        color="6f42c1",  # GitHub purple
                                        description="PR was merged in source repository"
                                    )
                                new_pr.add_to_labels(merged_label)
                                log_and_print(f"Added 'merged' label to PR #{new_pr.number}")
                            except Exception as e:
                                log_and_print(f"Error adding 'merged' label: {str(e)}", 'warning')
                        
                        # Close the PR
                        new_pr.edit(state="closed")
                        log_and_print(f"Closed PR #{new_pr.number} to match original PR state", 'success')
                        
                        # Process milestone for newly created PR
                        migrate_milestone_for_pr(pr, new_pr, target_repo, options)
                        
                        # Migrate labels
                        try:
                            if hasattr(pr, 'get_labels'):
                                pr_labels = list(pr.get_labels())
                                log_and_print(f"Retrieved {len(pr_labels)} labels using get_labels() method for PR #{pr.number}", 'info')
                            else:
                                # Fallback to labels property if method not available
                                pr_labels = pr.labels if hasattr(pr, 'labels') else []
                                log_and_print(f"Retrieved {len(pr_labels)} labels using labels property for PR #{pr.number}", 'info')
                            
                            # Process each label
                            for label in pr_labels:
                                try:
                                    log_and_print(f"Processing label: {label.name} (color: {label.color})")
                                    
                                    try:
                                        # Check if target label exists
                                        target_label = target_repo.get_label(label.name)
                                        log_and_print(f"Label '{label.name}' already exists in target repo")
                                    except GithubException:
                                        log_and_print(f"Label '{label.name}' not found in target repo, creating it")
                                        # Create the label
                                        label_color = label.color if hasattr(label, 'color') else "ededed"  # default light gray
                                        label_description = label.description if hasattr(label, 'description') else ""
                                        
                                        target_label = target_repo.create_label(
                                            name=label.name,
                                            color=label_color,
                                            description=label_description
                                        )
                                        log_and_print(f"Created label '{label.name}' in target repository", 'success')
                                    
                                    # Add label to PR
                                    new_pr.add_to_labels(target_label)
                                    log_and_print(f"Added label '{label.name}' to PR #{new_pr.number}", 'success')
                                except Exception as label_error:
                                    log_and_print(f"Error processing label: {str(label_error)}", 'error')
                        except Exception as labels_error:
                            log_and_print(f"Error retrieving or processing labels: {str(labels_error)}", 'error')
                        
                        # Migrate comments
                        comments_migrated = 0
                        for comment in pr.get_issue_comments():
                            try:
                                comment_body = f"*Originally commented by {comment.user.login} on {comment.created_at.strftime('%Y-%m-%d')}:*\n\n{comment.body}"
                                new_pr.create_issue_comment(comment_body)
                                comments_migrated += 1
                                # Add a small delay to prevent rate limiting
                                time.sleep(0.5)
                            except Exception as e:
                                log_and_print(f"Error migrating comment: {str(e)}", 'warning')
                        
                        log_and_print(f"Migrated {comments_migrated} comments to PR #{new_pr.number}")
                        
                        migration_count += 1
                        
                    except GithubException as e:
                        # Check for specific error indicating a PR already exists
                        if e.status == 422 and "A pull request already exists" in str(e.data.get('message', '')):
                            log_and_print(f"PR already exists for branches {pr.head.ref} → {pr.base.ref} in target repository - skipping", 'warning')
                            already_exists_count += 1
                        else:
                            log_and_print(f"GitHub API error creating PR #{pr.number} '{pr.title}': {str(e)}", 'error')
                            error_count += 1
            except Exception as e:
                log_and_print(f"Error processing PR #{pr.number}: {str(e)}", 'error')
                error_count += 1
                
                # Add a delay when hitting rate limits
                if "rate limit" in str(e).lower():
                    log_and_print("Rate limit hit, waiting for 60 seconds before continuing...", 'warning')
                    time.sleep(60)
        
        # Print summary for this repository
        log_and_print(f"PR migration summary for {source_repo_path} -> {target_repo_path}:", 'info')
        log_and_print(f"  Successfully migrated: {migration_count} PRs", 'success')
        log_and_print(f"  Already existing: {already_exists_count} PRs", 'warning')
        log_and_print(f"  Errors encountered: {error_count} PRs", 'error' if error_count > 0 else 'info')
        
        return migration_count, already_exists_count, error_count
        
    except Exception as e:
        log_and_print(f"Error during PR migration: {str(e)}", 'error')
        return 0, 0, 1

def main():
    """Main function to handle closed pull request migration from GHES to GHEC."""
    global SOURCE_TOKEN, TARGET_TOKEN
    global SOURCE_VERIFY_SSL, TARGET_VERIFY_SSL
    
    parser = argparse.ArgumentParser(description="Migrate closed GitHub pull requests from GHES to GHEC")
    parser.add_argument('-r', '--repo_file', type=str, required=True, 
                        help="Path to the file containing repository mappings (format: source_repo::target_repo)")
    parser.add_argument('-st', '--source_token_env', type=str, required=True, 
                        help="Environment variable name for Source GitHub token (GHES)")
    parser.add_argument('-dt', '--target_token_env', type=str, required=True, 
                        help="Environment variable name for Target GitHub token (GHEC)")
    parser.add_argument('-sc', '--source_cert_path', type=str, 
                        help="Path/location with filename of the Source GHES Certificate")
    parser.add_argument('-tc', '--target_cert_path', type=str, 
                        help="Path/location with filename of the Target GHEC Certificate")
    parser.add_argument('-o', '--output_folder', type=str, default='./output', 
                        help="Output folder for logs")
    parser.add_argument('--create-missing-branches', action='store_true', 
                        help="Attempt to create missing branches in target repository")
    parser.add_argument('--force', action='store_true', 
                        help="Force migration even if PRs already exist - will update existing PRs")
    
    args = parser.parse_args()
    
    # Get the migration input filename from the argument
    input_file_path = args.repo_file
    output_log_folder = args.output_folder
    
    # Extract the base filename without the extension
    base_filename = os.path.splitext(os.path.basename(input_file_path))[0]
    
    # Generate current datetime for filenames
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')
    
    # Create output directory if it doesn't exist
    output_folder = Path(output_log_folder)
    output_folder.mkdir(parents=True, exist_ok=True)
    
    # Set up logging
    migration_log_file = f"{output_log_folder}/CLOSED_PR_MIGRATION_LOG_{base_filename}_{current_datetime}.log"
    logging.basicConfig(
        filename=migration_log_file,
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )
    
    # Migration summary details file
    migration_summary_file = f"{output_log_folder}/CLOSED_PR_STATUS_{base_filename}_{current_datetime}.csv"
    
    # Get GitHub tokens from environment variables
    SOURCE_TOKEN = os.getenv(args.source_token_env)
    if not SOURCE_TOKEN:
        log_and_print(f"Environment variable '{args.source_token_env}' not set or empty", 'error')
        sys.exit(1)
    
    TARGET_TOKEN = os.getenv(args.target_token_env)
    if not TARGET_TOKEN:
        log_and_print(f"Environment variable '{args.target_token_env}' not set or empty", 'error')
        sys.exit(1)
    
    # Configure SSL verification
    SOURCE_VERIFY_SSL = args.source_cert_path if args.source_cert_path else False
    TARGET_VERIFY_SSL = args.target_cert_path if args.target_cert_path else False
    
    try:
        # Suppress all warnings during GitHub client initialization
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            # Create GitHub clients
            source_client = Github(base_url=GH_SOURCE_BASE_API_URL, auth=Auth.Token(str(SOURCE_TOKEN)), verify=SOURCE_VERIFY_SSL)
            target_client = Github(base_url=GH_TARGET_BASE_API_URL, auth=Auth.Token(str(TARGET_TOKEN)), verify=TARGET_VERIFY_SSL)
        
        # Read repository mappings from input file
        repo_mappings = load_repositories_from_file(args.repo_file, INPUT_FILE_DELIMITER)
        log_and_print("=== Starting Closed Pull Request Migration (GHES to GHEC) ===")
        
        # Test connections
        try:
            source_user = source_client.get_user().login
            log_and_print(f"Successfully connected to GHES as {source_user}", 'success')
        except Exception as e:
            log_and_print(f"Failed to connect to GHES: {str(e)}", 'error')
            sys.exit(1)
            
        try:
            target_user = target_client.get_user().login
            log_and_print(f"Successfully connected to GHEC as {target_user}", 'success')
        except Exception as e:
            log_and_print(f"Failed to connect to GHEC: {str(e)}", 'error')
            sys.exit(1)
        
        # Set migration options
        options = {
            'migrate_labels': True,
            'migrate_comments': True,
            'migrate_milestones': True,
            'create_missing_branches': args.create_missing_branches,
            'force': args.force
        }
        
        log_and_print(f"Migration options: {options}", 'info')
        
        # Initialize counters for summary
        total_migrated = 0
        total_existing = 0
        total_errors = 0
        
        # Check if the summary file exists, and if so, delete it
        if os.path.exists(migration_summary_file):
            os.remove(migration_summary_file)
        
        # Write summary header
        with open(migration_summary_file, 'w', newline='') as csvfile:
            writer = csv.writer(csvfile)
            writer.writerow(['source_repo', 'target_repo', 'total_prs', 'migrated_prs', 'already_existing', 'errors', 'labels_status'])
        
        # Process each repository pair
        for i, (source_repo, target_repo) in enumerate(repo_mappings, 1):
            print_migration_header(source_repo, "Migrating Closed PRs", f"{i}/{len(repo_mappings)}")
            
            # Migrate PRs for this repository pair
            migrated, existing, errors = migrate_closed_pull_requests(
                source_repo, target_repo, source_client, target_client, options
            )
            
            # Update totals
            total_migrated += migrated
            total_existing += existing
            total_errors += errors
            
            # Write migration summary for this repository
            with open(migration_summary_file, 'a', newline='') as csvfile:
                writer = csv.writer(csvfile)
                writer.writerow([
                    source_repo, 
                    target_repo, 
                    migrated + existing + errors, 
                    migrated, 
                    existing, 
                    errors,
                    "success" if migrated > 0 else "no_labels" if migrated == 0 and existing > 0 else "failed"
                ])
            
            log_and_print(f"Completed PR migration for {source_repo} -> {target_repo}", "success")
        
        # Print overall summary
        log_and_print("=== Closed Pull Request Migration Summary ===", "info")
        log_and_print(f"Total repositories processed: {len(repo_mappings)}", "info")
        log_and_print(f"Total PRs migrated: {total_migrated}", "success")
        log_and_print(f"Total PRs already existing: {total_existing}", "warning")
        log_and_print(f"Total errors: {total_errors}", "error" if total_errors > 0 else "info")
        log_and_print(f"Migration summary saved to {migration_summary_file}", "success")
        log_and_print("=== Closed Pull Request Migration Completed ===", "success")
        
    except Exception as e:
        log_and_print(f"Fatal error during PR migration: {str(e)}", 'error')
        sys.exit(1)
    finally:
        if 'source_client' in locals():
            source_client.close()
        if 'target_client' in locals():
            target_client.close()
        
        # Exit with appropriate code
        if 'total_errors' in locals() and total_errors > 0:
            sys.exit(1)

if __name__ == "__main__":
    main()
