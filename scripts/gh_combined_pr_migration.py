#!/usr/bin/env python3

import os
import sys
import logging
import argparse
import datetime
import time
import warnings
import urllib3
from pathlib import Path
import csv
from github import Github
from github import Auth
from github.GithubException import GithubException
from urllib3.exceptions import InsecureRequestWarning

# Current datetime for logging
CURRENT_DATETIME = datetime.datetime.now().strftime('%d%b%Y_%H%M%S')

# Global variables for tokens   
SOURCE_TOKEN = None
TARGET_TOKEN = None

# Global variables for SSL verification
SOURCE_VERIFY_SSL = True
TARGET_VERIFY_SSL = True

# Global variables for API URLs
GH_SOURCE_BASE_API_URL = "https://api.github.com"
GH_TARGET_BASE_API_URL = "https://api.github.com"

# Repository input file delimiter - supports both :: and , for compatibility
INPUT_FILE_DELIMITER = "::"

# Disable InsecureRequestWarning messages
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
# Suppress all warnings
warnings.filterwarnings("ignore", category=urllib3.exceptions.InsecureRequestWarning)

# ANSI color codes for terminal output
RED = '\033[31m'
GREEN = '\033[32m'
YELLOW = '\033[33m'
BLUE = '\033[94m'
CYAN = '\033[96m'
MAGENTA = '\033[95m'
RESET = '\033[0m'
BOLD = '\033[1m'

def log_and_print(message, log_level='info'):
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
                        # Try both :: and , as separators for compatibility
                        if '::' in line:
                            source_repo, target_repo = map(str.strip, line.split('::'))
                        elif ',' in line:
                            source_repo, target_repo = map(str.strip, line.split(','))
                        else:
                            log_and_print(f"Warning: Line '{line}' does not contain '::' or ',' separator - skipping", 'warning')
                            continue
                        repos.append((source_repo, target_repo))
        
        log_and_print(f"Successfully loaded {len(repos)} repository mappings:")
        for i, (src, tgt) in enumerate(repos[:5]):  # Show first 5 mappings
            log_and_print(f"  {i+1}. {src} → {tgt}")
        if len(repos) > 5:
            log_and_print(f"  ... and {len(repos) - 5} more mappings")
        return repos
    except Exception as e:
        log_and_print(f"Error loading repository mappings: {str(e)}", 'error')
        raise

def create_github_client(base_url, token, verify=True):
    try:
        github_client = Github(base_url=base_url, auth=Auth.Token(str(token)), verify=verify)
        return github_client
    except Exception as e:
        log_and_print(f"Error creating GitHub client: {str(e)}", 'error')
        raise

def create_branch_if_missing(target_repo, branch_name, base_commit_sha):
    """Create a branch in target repo if it doesn't exist
    Args:
        target_repo: Target repository object
        branch_name: Name of the branch to create
        base_commit_sha: SHA of the base commit to create from
    Returns:
        True if branch exists or was created, False otherwise
    """
    try:
        target_repo.get_branch(branch_name)
        return True  # Branch exists
    except GithubException:
        try:
            # Create the new branch
            target_repo.create_git_ref(f"refs/heads/{branch_name}", base_commit_sha)
            log_and_print(f"Created missing branch '{branch_name}' in target repository", 'success')
            
            # Create a placeholder file to ensure there's at least one difference
            try:
                # Create a placeholder commit on the new branch
                placeholder_content = f"# Placeholder file\nThis file was created to ensure the branch has at least one unique commit.\nCreated during PR migration."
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
                    # Create the milestone in the target repo
                    try:
                        log_and_print(f"Creating milestone '{source_pr.milestone.title}' in target repo", 'info')
                        target_milestone = target_repo.create_milestone(
                            title=source_pr.milestone.title,
                            state=source_pr.milestone.state,
                            description=source_pr.milestone.description or "",
                            due_on=source_pr.milestone.due_on
                        )
                        log_and_print(f"Created milestone '{target_milestone.title}' in target repo", 'success')
                    except Exception as e:
                        log_and_print(f"Failed to create milestone '{source_pr.milestone.title}' in target repo: {str(e)}", 'warning')
                        log_and_print(f"Milestone '{source_pr.milestone.title}' not found in target repo and creation failed", 'warning')
                
                # Apply milestone to PR
                if target_milestone:
                    try:
                        # The PyGithub library doesn't support directly setting milestone with edit() on a PR
                        # We need to use the issue object associated with the PR instead
                        issue_number = target_pr.number
                        issue = target_repo.get_issue(issue_number)
                        issue.edit(milestone=target_milestone)
                        log_and_print(f"Applied milestone '{target_milestone.title}' to PR #{target_pr.number}", 'success')
                    except Exception as e:
                        log_and_print(f"Error adding milestone to PR: {str(e)}", 'error')
        except Exception as e:
            log_and_print(f"Error during milestone migration: {str(e)}", 'error')
    else:
        log_and_print(f"Milestone migration disabled by options", 'info')

def migrate_open_pull_requests(source_repo_path, target_repo_path, source_client, target_client, options):
    """Migrate open pull requests from source repository to target repository.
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
        
        # Get pull requests from the source repository
        pull_requests = source_repo.get_pulls(state="open")
        log_and_print(f"Found {pull_requests.totalCount} open pull requests to migrate from {source_repo_path}")
        
        migration_count = 0
        already_exists_count = 0
        error_count = 0
        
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
                    log_and_print(f"PR with title '{pr.title}' already exists - updating labels due to force flag", 'info')
                    new_pr = existing_pr  # Use existing PR for label migration
                    
                    # Process milestone for existing PR when force is enabled
                    migrate_milestone_for_pr(pr, new_pr, target_repo, options)
                else:
                    # Create PR in target repository
                    # Note: This assumes branches with same names exist in target repo
                    try:
                        # Check if source branch exists
                        try:
                            target_repo.get_branch(pr.head.ref)
                        except GithubException:
                            if not options.get('skip_create_missing_branches', False):
                                if not create_branch_if_missing(target_repo, pr.head.ref, pr.head.sha):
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
                        
                        # Process milestone for newly created PR
                        migrate_milestone_for_pr(pr, new_pr, target_repo, options)
                        
                        # Migrate labels if enabled
                        if options.get('migrate_labels', True):
                            # First try to get labels using get_labels() method if available
                            try:
                                if hasattr(pr, 'get_labels'):
                                    pr_labels = list(pr.get_labels())
                                    log_and_print(f"Retrieved {len(pr_labels)} labels using get_labels() method for PR #{pr.number}", 'info')
                                else:
                                    # Fallback to labels property if method not available
                                    pr_labels = pr.labels if hasattr(pr, 'labels') else []
                                    log_and_print(f"Retrieved {len(pr_labels)} labels using labels property for PR #{pr.number}", 'info')
                                
                                if not pr_labels:
                                    log_and_print(f"No labels found for PR #{pr.number}", 'warning')
                                
                                # Process each label
                                for label in pr_labels:
                                    try:
                                        log_and_print(f"Processing label: {label.name} (color: {label.color})")
                                        
                                        try:
                                            # Check if target label exists
                                            target_label = target_repo.get_label(label.name)
                                            log_and_print(f"Label '{label.name}' already exists in target repo")
                                        except GithubException as e:
                                            log_and_print(f"Label '{label.name}' not found in target repo, creating it")
                                            # Create the label with error handling
                                            try:
                                                label_color = label.color if hasattr(label, 'color') else "ededed"  # default light gray
                                                label_description = label.description if hasattr(label, 'description') else ""
                                                
                                                target_label = target_repo.create_label(
                                                    name=label.name,
                                                    color=label_color,
                                                    description=label_description
                                                )
                                                log_and_print(f"Created label '{label.name}' in target repository", 'success')
                                            except Exception as create_error:
                                                log_and_print(f"Failed to create label '{label.name}': {str(create_error)}", 'error')
                                                continue
                                        
                                        # Add label to PR with error handling
                                        try:
                                            new_pr.add_to_labels(target_label)
                                            log_and_print(f"Added label '{label.name}' to PR #{new_pr.number}", 'success')
                                        except Exception as add_error:
                                            log_and_print(f"Failed to add label '{label.name}' to PR: {str(add_error)}", 'error')
                                    
                                    except Exception as label_error:
                                        log_and_print(f"Error processing label: {str(label_error)}", 'error')
                            
                            except Exception as labels_error:
                                log_and_print(f"Error retrieving or processing labels: {str(labels_error)}", 'error')
                        else:
                            log_and_print(f"Label migration disabled by options: {options.get('migrate_labels')}", 'warning')
                        
                        # Migrate comments if enabled
                        if options.get('migrate_comments', True):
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
                        # Check for the specific error message indicating a PR already exists
                        if e.status == 422 and "A pull request already exists" in str(e.data.get('message', '')):
                            log_and_print(f"PR already exists for branches {pr.head.ref} → {pr.base.ref} in target repository - skipping", 'warning')
                            already_exists_count += 1
                        else:
                            log_and_print(f"GitHub API error creating PR #{pr.number} '{pr.title}': {str(e)}", 'error')
                            error_count += 1
            except Exception as e:
                log_and_print(f"Error processing PR #{pr.number}: {str(e)}", 'error')
                error_count += 1
        
        log_and_print(f"Open PR migration summary for {source_repo_path} -> {target_repo_path}:", 'info')
        log_and_print(f"  Successfully migrated: {migration_count} PRs", 'success')
        log_and_print(f"  Already existing: {already_exists_count} PRs", 'warning')
        log_and_print(f"  Errors encountered: {error_count} PRs", 'error' if error_count > 0 else 'info')
        
        return migration_count, already_exists_count, error_count
    except Exception as e:
        log_and_print(f"Error during PR migration: {str(e)}", 'error')
        return 0, 0, 0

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
        
        # Convert to list and sort by closed_at date (oldest first)
        sorted_pull_requests = sorted(list(pull_requests), key=lambda pr: pr.closed_at)
        log_and_print(f"Sorted {len(sorted_pull_requests)} closed pull requests by closing date (oldest first)")
        
        # Initialize counters
        migration_count = 0
        already_exists_count = 0
        error_count = 0
        
        # Process each PR in order of closing date
        for pr in sorted_pull_requests:
            try:
                log_and_print(f"Processing Closed PR #{pr.number}: {pr.title} (closed on {pr.closed_at.strftime('%Y-%m-%d %H:%M:%S')})")
                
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
                    
                    # Migrate labels if enabled
                    if options.get('migrate_labels', True):
                        try:
                            # Get source PR labels
                            if hasattr(pr, 'get_labels'):
                                pr_labels = list(pr.get_labels())
                                log_and_print(f"Retrieved {len(pr_labels)} labels using get_labels() method for PR #{pr.number}", 'info')
                            else:
                                # Fallback to labels property if method not available
                                pr_labels = pr.labels if hasattr(pr, 'labels') else []
                                log_and_print(f"Retrieved {len(pr_labels)} labels using labels property for PR #{pr.number}", 'info')
                            
                            # Get existing labels on target PR
                            target_pr_labels = []
                            try:
                                if hasattr(existing_pr, 'get_labels'):
                                    target_pr_labels = list(existing_pr.get_labels())
                                else:
                                    target_pr_labels = existing_pr.labels if hasattr(existing_pr, 'labels') else []
                                
                                log_and_print(f"Target PR has {len(target_pr_labels)} existing labels", 'info')
                            except Exception as e:
                                log_and_print(f"Error retrieving target PR labels: {str(e)}", 'warning')
                            
                            # Create mapping of existing target labels by name for quick lookup
                            target_pr_label_names = [label.name for label in target_pr_labels]
                            
                            # Process each source label
                            labels_added = 0
                            for label in pr_labels:
                                try:
                                    log_and_print(f"Processing label: {label.name} (color: {label.color})")
                                    
                                    # Skip if label already exists on target PR
                                    if label.name in target_pr_label_names:
                                        log_and_print(f"Label '{label.name}' already applied to target PR - skipping")
                                        continue
                                    
                                    # Check if the label exists in target repo
                                    target_label = None
                                    try:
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
                                    if target_label:
                                        existing_pr.add_to_labels(target_label)
                                        labels_added += 1
                                        log_and_print(f"Added label '{label.name}' to PR #{existing_pr.number}", 'success')
                                except Exception as label_error:
                                    log_and_print(f"Error processing label: {str(label_error)}", 'error')
                            
                            if labels_added > 0:
                                log_and_print(f"Added {labels_added} new labels to PR #{existing_pr.number}", 'success')
                            else:
                                log_and_print(f"No new labels to add to PR #{existing_pr.number}", 'info')
                        except Exception as labels_error:
                            log_and_print(f"Error retrieving or processing labels: {str(labels_error)}", 'error')
                    
                    # Migrate comments if enabled
                    if options.get('migrate_comments', True):
                        try:
                            # Fetch all source and target comments
                            source_issue = source_repo.get_issue(pr.number)
                            source_issue_comments = list(source_issue.get_comments())
                            
                            target_issue = target_repo.get_issue(existing_pr.number)
                            target_issue_comments = list(target_issue.get_comments())
                            
                            source_review_comments = list(pr.get_comments())
                            target_review_comments = []
                            try:
                                target_review_comments = list(existing_pr.get_comments())
                            except Exception as e:
                                log_and_print(f"Warning: Could not get review comments from target PR: {str(e)}", 'warning')
                                
                            source_reviews = list(pr.get_reviews())
                            target_reviews = []
                            try:
                                target_reviews = list(existing_pr.get_reviews())
                            except Exception as e:
                                log_and_print(f"Warning: Could not get reviews from target PR: {str(e)}", 'warning')
                            
                            total_source_comments = len(source_issue_comments) + len(source_review_comments) + len(source_reviews)
                            total_target_comments = len(target_issue_comments) + len(target_review_comments) + len(target_reviews)
                            
                            log_and_print(f"Checking for comments to migrate (source: {total_source_comments}, target: {total_target_comments})", 'info')
                            
                            # Track migrated comments
                            comments_migrated = 0
                            
                            # 1. Migrate issue comments
                            for comment in source_issue_comments:
                                # Format the comment with attribution
                                comment_body = f"*Originally commented by {comment.user.login} on {comment.created_at.strftime('%Y-%m-%d')}:*\n\n{comment.body}"
                                
                                # Check if comment already exists by checking for the formatted attribution line
                                comment_exists = False
                                for t_comment in target_issue_comments:
                                    if f"*Originally commented by {comment.user.login} on" in t_comment.body:
                                        comment_exists = True
                                        break
                                
                                if not comment_exists:
                                    target_issue.create_comment(comment_body)
                                    comments_migrated += 1
                                    log_and_print(f"Migrated issue comment from {comment.user.login}", 'success')
                                    # Add small delay to prevent rate limiting
                                    time.sleep(0.5)
                            
                            log_and_print(f"Migrated {comments_migrated} new comments to PR #{existing_pr.number}")
                        except Exception as e:
                            log_and_print(f"Error migrating comments: {str(e)}", 'error')
                else:
                    # Get the commit SHA for the PR's head ref
                    try:
                        log_and_print(f"\n\n PR details: # pr.number:  {pr.number} \n pr.title:  {pr.title} , pr.state: {pr.state} , pr.head.ref: {pr.head.ref} , pr.base.ref: {pr.base.ref} , pr.merge_commit_sha: {pr.merge_commit_sha}  ")
                        head_commit_sha = pr.head.sha
                        log_and_print(f"Head commit SHA for PR #{pr.number}: {head_commit_sha}", 'info')
                    except Exception as e:
                        log_and_print(f"Error retrieving head commit SHA for PR #{pr.number}: {str(e)}", 'error')

                    # Create a new PR in the target repository
                    try:
                        # Check if source branch exists in target
                        try:
                            target_repo.get_branch(pr.head.ref)
                        except GithubException:
                            if not options.get('skip_create_missing_branches', False):
                                if not create_branch_if_missing(target_repo, pr.head.ref, pr.head.sha):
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
                            f"*Original PR was CLOSED/MERGED.*\n\n"
                            f"---\n\n"
                        )
                        
                        new_body = migration_notice + (pr.body or "")
                        
                        # Create the PR
                        new_pr = target_repo.create_pull(
                            title=pr.title,
                            body=new_body,
                            head=pr.head.ref,
                            base=pr.base.ref,
                            maintainer_can_modify=True
                        )
                        
                        log_and_print(f"Created PR #{new_pr.number}: {new_pr.title} ({pr.head.ref} → {pr.base.ref})", 'success')
                        
                        # If the original PR was merged, add merged label
                        if pr.merged:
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
                        
                        # Close the PR to match original state
                        new_pr.edit(state="closed")
                        log_and_print(f"Closed PR #{new_pr.number} to match original PR state", 'success')
                        
                        # Process milestone for newly created PR
                        migrate_milestone_for_pr(pr, new_pr, target_repo, options)
                        
                        # Migrate labels if enabled
                        if options.get('migrate_labels', True):
                            # First try to get labels using get_labels() method if available
                            try:
                                if hasattr(pr, 'get_labels'):
                                    pr_labels = list(pr.get_labels())
                                else:
                                    # Fallback to labels property if method not available
                                    pr_labels = pr.labels if hasattr(pr, 'labels') else []
                                
                                # Process each label
                                for label in pr_labels:
                                    try:
                                        log_and_print(f"Processing label: {label.name}")
                                        
                                        try:
                                            # Check if target label exists
                                            target_label = target_repo.get_label(label.name)
                                        except GithubException:
                                            # Create the label
                                            label_color = label.color if hasattr(label, 'color') else "ededed"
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
                        
                        # Migrate comments if enabled
                        if options.get('migrate_comments', True):
                            comments_migrated = 0
                            
                            # 1. Migrate issue comments
                            source_issue = source_repo.get_issue(pr.number)
                            for comment in source_issue.get_comments():
                                try:
                                    comment_body = f"*Originally commented by {comment.user.login} on {comment.created_at.strftime('%Y-%m-%d')}:*\n\n{comment.body}"
                                    target_issue = target_repo.get_issue(new_pr.number)
                                    target_issue.create_comment(comment_body)
                                    comments_migrated += 1
                                    # Add a small delay to prevent rate limiting
                                    time.sleep(0.5)
                                except Exception as e:
                                    log_and_print(f"Error migrating issue comment: {str(e)}", 'warning')
                            
                            # 2. Migrate PR review comments (inline comments)
                            try:
                                for comment in pr.get_comments():
                                    try:
                                        # For PR review comments, we can only add them as regular comments
                                        comment_body = (
                                            f"*Originally commented by {comment.user.login} on {comment.created_at.strftime('%Y-%m-%d')} "
                                            f"on file {comment.path} line {comment.position or 'unknown'}:*\n\n"
                                            f"```\n{comment.body}\n```"
                                        )
                                        target_issue = target_repo.get_issue(new_pr.number)
                                        target_issue.create_comment(comment_body)
                                        comments_migrated += 1
                                        # Add a small delay to prevent rate limiting
                                        time.sleep(0.5)
                                    except Exception as e:
                                        log_and_print(f"Error migrating review comment: {str(e)}", 'warning')
                            except Exception as e:
                                log_and_print(f"Error retrieving PR review comments: {str(e)}", 'warning')
                            
                            # 3. Migrate PR reviews
                            try:
                                for review in pr.get_reviews():
                                    try:
                                        if review.body and review.body.strip():
                                            review_body = (
                                                f"*Originally reviewed by {review.user.login} on {review.submitted_at.strftime('%Y-%m-%d')} "
                                                f"with state {review.state}:*\n\n"
                                                f"{review.body}"
                                            )
                                            target_issue = target_repo.get_issue(new_pr.number)
                                            target_issue.create_comment(review_body)
                                            comments_migrated += 1
                                            # Add a small delay to prevent rate limiting
                                            time.sleep(0.5)
                                    except Exception as e:
                                        log_and_print(f"Error migrating review: {str(e)}", 'warning')
                            except Exception as e:
                                log_and_print(f"Error retrieving PR reviews: {str(e)}", 'warning')
                            
                            log_and_print(f"Migrated {comments_migrated} comments to PR #{new_pr.number}")
                        
                        # Delete the branch after the closed PR is created if option is enabled
                        if not options.get('skip_create_missing_branches', False):
                            try:
                                # Branch reference format must be refs/heads/branch_name
                                branch_ref = f"refs/heads/{pr.head.ref}"
                                target_repo.get_git_ref(branch_ref.replace('refs/', '')).delete()
                                log_and_print(f"Deleted branch '{pr.head.ref}' after PR #{new_pr.number} was migrated and closed", 'success')
                            except Exception as branch_error:
                                log_and_print(f"Error deleting branch '{pr.head.ref}': {str(branch_error)}", 'warning')
                                # Continue with migration regardless of branch deletion success
                        
                        migration_count += 1
                        
                    except GithubException as e:
                        # Check for the specific error message indicating a PR already exists
                        if e.status == 422 and "A pull request already exists" in str(e.data.get('message', '')):
                            log_and_print(f"PR already exists for branches {pr.head.ref} → {pr.base.ref} in target repository - skipping", 'warning')
                            already_exists_count += 1
                        else:
                            log_and_print(f"GitHub API error creating PR #{pr.number} '{pr.title}': {str(e)}", 'error')
                            error_count += 1
                    
            except Exception as e:
                log_and_print(f"Error processing PR #{pr.number}: {str(e)}", 'error')
                error_count += 1
        
        log_and_print(f"Closed PR migration summary for {source_repo_path} -> {target_repo_path}:", 'info')
        log_and_print(f"  Successfully migrated: {migration_count} PRs", 'success')
        log_and_print(f"  Already existing: {already_exists_count} PRs", 'warning')
        log_and_print(f"  Errors encountered: {error_count} PRs", 'error' if error_count > 0 else 'info')
        
        return migration_count, already_exists_count, error_count
    except Exception as e:
        log_and_print(f"Error during closed PR migration: {str(e)}", 'error')
        return 0, 0, 0

def main():
    """Main function to handle pull request migration from source to target GitHub repositories."""
    # Set up argument parser
    parser = argparse.ArgumentParser(description='Migrate pull requests from source GitHub repository to target GitHub repository')
    parser.add_argument('-r', '--repo_file', type=str, required=True, help="Path to the file containing repository mappings (format: source_repo::target_repo)")
    parser.add_argument('-su', '--source_api_url', type=str, default='https://api.github.com', help="Source GitHub API URL (default: api.github.com)")
    parser.add_argument('-tu', '--target_api_url', type=str, default='https://api.github.com', help="Target GitHub API URL (default: api.github.com)")
    parser.add_argument('-st', '--source_token_env', type=str, default='GH_SOURCE_TOKEN', help="Environment variable name for Source GitHub token")
    parser.add_argument('-dt', '--target_token_env', type=str, default='GH_TARGET_TOKEN', help="Environment variable name for Target GitHub token")
    parser.add_argument('-sc', '--source_cert_path', type=str, help="Path/location with filename of the Source Certificate")
    parser.add_argument('-tc', '--target_cert_path', type=str, help="Path/location with filename of the Target Certificate")
    parser.add_argument('-o', '--output_folder', type=str, default='./output', help="Output folder for logs")
    parser.add_argument('-f', '--force', action='store_true', help="Force update of existing PRs")
    parser.add_argument('--skip_create_missing_branches', action='store_true', help="Skip creating missing branches in target repo (by default, branches will be created and branches for closed PRs will be deleted after migration)")
    parser.add_argument('--skip_labels', action='store_true', help="Skip label migration")
    parser.add_argument('--skip_milestones', action='store_true', help="Skip milestone migration")
    parser.add_argument('--skip_open_prs', action='store_true', help="Skip migrating open PRs")
    parser.add_argument('--skip_closed_prs', action='store_true', help="Skip migrating closed PRs")
    
    args = parser.parse_args()
    
    # Create output folder if it doesn't exist
    os.makedirs(args.output_folder, exist_ok=True)
    
    # Set up logging
    log_file = os.path.join(args.output_folder, f"pr_migration_{CURRENT_DATETIME}.log")
    logging.basicConfig(
        filename=log_file,
        level=logging.INFO,
        format='%(asctime)s%(message)s',
        datefmt='%d%b%Y_%H%M%S'
    )
    
    log_and_print(f"Starting pull request migration process")
    log_and_print(f"Log file: {log_file}")
    
    # Check for required environment variables and setup github connections
    global SOURCE_TOKEN, TARGET_TOKEN, SOURCE_VERIFY_SSL, TARGET_VERIFY_SSL
    global GH_SOURCE_BASE_API_URL, GH_TARGET_BASE_API_URL
    
    # Set API URLs from arguments
    GH_SOURCE_BASE_API_URL = args.source_api_url
    GH_TARGET_BASE_API_URL = args.target_api_url
    
    # Load tokens from environment variables
    SOURCE_TOKEN = os.environ.get(args.source_token_env)
    if not SOURCE_TOKEN:
        log_and_print(f"{args.source_token_env} environment variable not set. Please set this variable.", 'error')
        sys.exit(1)
    
    TARGET_TOKEN = os.environ.get(args.target_token_env)
    if not TARGET_TOKEN:
        log_and_print(f"{args.target_token_env} environment variable not set. Please set this variable.", 'error')
        sys.exit(1)
    
    # Set SSL verification settings based on certificate paths
    SOURCE_VERIFY_SSL = args.source_cert_path if args.source_cert_path else True
    TARGET_VERIFY_SSL = args.target_cert_path if args.target_cert_path else True
    
    # Load repository mappings
    try:
        repo_mappings = load_repositories_from_file(args.repo_file)
        if not repo_mappings:
            log_and_print("No repository mappings found in file. Exiting.", 'error')
            sys.exit(1)
    except Exception as e:
        log_and_print(f"Error loading repository mappings: {str(e)}", 'error')
        sys.exit(1)
    
    # Create GitHub clients with appropriate SSL verification settings
    try:
        source_client = create_github_client(GH_SOURCE_BASE_API_URL, SOURCE_TOKEN, SOURCE_VERIFY_SSL)
        target_client = create_github_client(GH_TARGET_BASE_API_URL, TARGET_TOKEN, TARGET_VERIFY_SSL)
        
        # Test connections
        source_user = source_client.get_user().login
        target_user = target_client.get_user().login
        log_and_print(f"Connected to source GitHub as {source_user}")
        log_and_print(f"Connected to target GitHub as {target_user}")
    except Exception as e:
        log_and_print(f"Error connecting to GitHub: {str(e)}", 'error')
        sys.exit(1)
    
    # Set up migration options
    options = {
        'force': args.force,
        'skip_create_missing_branches': args.skip_create_missing_branches,
        'migrate_labels': not args.skip_labels,
        'migrate_milestones': not args.skip_milestones,
        'migrate_comments': True,  # Always migrate comments
    }
    
    # Process each repository mapping
    total_open_migrated = 0
    total_closed_migrated = 0
    total_errors = 0
    
    for index, (source_repo, target_repo) in enumerate(repo_mappings):
        print_migration_header(source_repo, phase="Starting Migration", counter=f"{index+1}/{len(repo_mappings)}")
        log_and_print(f"Processing repository mapping: {source_repo} -> {target_repo}")
        
        # Migrate open PRs if not skipped
        if not args.skip_open_prs:
            log_and_print("Processing open pull requests...")
            open_migrated, open_existing, open_errors = migrate_open_pull_requests(
                source_repo, target_repo, source_client, target_client, options
            )
            total_open_migrated += open_migrated
            total_errors += open_errors
        else:
            log_and_print("Skipping open pull requests as requested.")
        
        # Migrate closed PRs if not skipped
        if not args.skip_closed_prs:
            log_and_print("Processing closed pull requests...")
            closed_migrated, closed_existing, closed_errors = migrate_closed_pull_requests(
                source_repo, target_repo, source_client, target_client, options
            )
            total_closed_migrated += closed_migrated
            total_errors += closed_errors
        else:
            log_and_print("Skipping closed pull requests as requested.")
        
        log_and_print(f"Completed migration for {source_repo} -> {target_repo}", 'success')
        print_migration_header(source_repo, phase="Completed Migration", counter=f"{index+1}/{len(repo_mappings)}")
    
    # Final summary
    log_and_print("========== MIGRATION SUMMARY ==========", 'info')
    log_and_print(f"Total repositories processed: {len(repo_mappings)}", 'info')
    log_and_print(f"Total open PRs migrated: {total_open_migrated}", 'success')
    log_and_print(f"Total closed PRs migrated: {total_closed_migrated}", 'success')
    log_and_print(f"Total errors encountered: {total_errors}", 'error' if total_errors > 0 else 'info')
    log_and_print("Migration process completed.", 'success')


if __name__ == "__main__":
    main()
