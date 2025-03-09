import os
import logging
import datetime
import argparse
from github import Github
from github.GithubException import GithubException
import csv
import time

def log_and_print(message, log_level='info'):
    """Write to log file and print to console with appropriate formatting"""
    RED = '\033[31m'
    GREEN = '\033[32m'
    ORANGE = '\033[38;5;214m'
    RESET = '\033[0m'
    
    log_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M%S')
    
    if log_level.lower() == 'error':
        logging.error(f": {message}")
        print(f"{RED}{log_datetime}: ERROR: {message}{RESET}")
    elif log_level.lower() == 'success':
        logging.info(f": {message}")
        print(f"{GREEN}{log_datetime}: SUCCESS: {message}{RESET}")
    elif log_level.lower() == 'warning':
        logging.warning(f": {message}")
        print(f"{ORANGE}{log_datetime}: WARNING: {message}{RESET}")
    else:
        logging.info(f": {message}")
        print(f"{log_datetime}: INFO: {message}")

def load_repositories_from_file(repo_file_path):
    """Load repository mappings from a file.
    
    Expected format:
    source_repo::target_repo
    
    Args:
        repo_file_path: Path to the repository mapping file
        
    Returns:
        List of tuples containing (source_repo, target_repo)
    """
    INPUT_FILE_DELIMITER = "::"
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
                        source_repo, target_repo = map(str.strip, line.split(INPUT_FILE_DELIMITER))
                        repos.append((source_repo, target_repo))
        
        log_and_print(f"Successfully loaded {len(repos)} repository mappings:")
        return repos
    except Exception as e:
        log_and_print(f"Error loading repository mappings: {str(e)}", 'error')
        raise

def create_github_client(base_url, token, cert_path=None):
    """Create a GitHub client with certificate validation."""
    try:
        github_client = Github(token, base_url=base_url, verify=cert_path)
        return github_client
    except Exception as e:
        log_and_print(f"Error creating GitHub client: {str(e)}", 'error')
        raise

def migrate_pull_requests(source_repo_path, target_repo_path, source_client, target_client, options):
    """Migrate pull requests from source repository to target repository."""
    try:
        source_repo = source_client.get_repo(source_repo_path)
        target_repo = target_client.get_repo(target_repo_path)
        
        # Get pull requests from the source repository
        pull_requests = source_repo.get_pulls(state=options.get('pr_state', 'open'))
        log_and_print(f"Found {pull_requests.totalCount} pull requests to migrate from {source_repo_path}")
        
        migration_count = 0
        already_exists_count = 0
        error_count = 0
        
        for pr in pull_requests:
            try:
                log_and_print(f"Processing PR #{pr.number}: {pr.title}")
                
                # Check if PR already exists in target by title (basic check)
                existing_prs = list(target_repo.get_pulls(state='all', head=f"{target_repo.owner.login}:{pr.head.ref}", base=pr.base.ref))
                
                if any(existing_pr.title == pr.title for existing_pr in existing_prs):
                    log_and_print(f"PR with title '{pr.title}' and same head/base already exists in target repository - skipping", 'warning')
                    already_exists_count += 1
                    continue
                
                # Create PR in target repository
                # Note: This assumes branches with same names exist in target repo
                try:
                    # Check if source branch exists
                    try:
                        target_repo.get_branch(pr.head.ref)
                    except GithubException:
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
                    
                    # Migrate labels if enabled
                    if options.get('migrate_labels', True):
                        for label in pr.labels:
                            try:
                                # Try to get existing label or create a new one
                                try:
                                    target_label = target_repo.get_label(label.name)
                                except GithubException:
                                    # Create the label if it doesn't exist
                                    target_label = target_repo.create_label(
                                        name=label.name,
                                        color=label.color,
                                        description=label.description or ""
                                    )
                                    log_and_print(f"Created label '{label.name}' in target repository")
                                
                                # Add label to the PR
                                new_pr.add_to_labels(target_label)
                                log_and_print(f"Added label '{label.name}' to PR #{new_pr.number}")
                            except Exception as e:
                                log_and_print(f"Error adding label '{label.name}' to PR: {str(e)}", 'warning')
                    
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
                    log_and_print(f"GitHub API error creating PR: {str(e)}", 'error')
                    error_count += 1
            except Exception as e:
                log_and_print(f"Error processing PR #{pr.number}: {str(e)}", 'error')
                error_count += 1
        
        log_and_print(f"PR migration summary for {source_repo_path} -> {target_repo_path}:", 'info')
        log_and_print(f"  Successfully migrated: {migration_count} PRs", 'success')
        log_and_print(f"  Already existing: {already_exists_count} PRs", 'warning')
        log_and_print(f"  Errors encountered: {error_count} PRs", 'error' if error_count > 0 else 'info')
        
    except Exception as e:
        log_and_print(f"Error during PR migration: {str(e)}", 'error')

def main():
    """Main function to handle pull request migration."""
    parser = argparse.ArgumentParser(description="Migrate GitHub pull requests between repositories")
    parser.add_argument('-i', '--input_file', type=str, required=True, help="Input file containing repository mappings (format: source_repo::target_repo)")
    parser.add_argument('-st', '--source_token_env', type=str, required=True, help="Environment variable name for Source GitHub token")
    parser.add_argument('-dt', '--target_token_env', type=str, required=True, help="Environment variable name for Target GitHub token")
    parser.add_argument('-sc', '--source_cert_path', type=str, help="Path to Source GitHub certificate")
    parser.add_argument('-tc', '--target_cert_path', type=str, help="Path to Target GitHub certificate")
    parser.add_argument('-o', '--output_folder', type=str, default='./output', help="Output folder for logs")
    parser.add_argument('--source_url', type=str, default="https://github.example.com/api/v3", help="Source GitHub API URL")
    parser.add_argument('--target_url', type=str, default="https://api.github.com", help="Target GitHub API URL")
    parser.add_argument('--pr_state', type=str, default="open", choices=["open", "closed", "all"], help="Pull request state to migrate (open, closed, all)")
    parser.add_argument('--no_labels', action='store_true', help="Don't migrate PR labels")
    parser.add_argument('--no_comments', action='store_true', help="Don't migrate PR comments")
    
    args = parser.parse_args()
    
    # Create output directory if it doesn't exist
    os.makedirs(args.output_folder, exist_ok=True)
    
    # Setup logging
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')
    logging.basicConfig(
        filename=f"{args.output_folder}/PR_MIGRATION_LOG_{current_datetime}.log",
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )
    
    # Get GitHub tokens from environment variables
    source_token = os.getenv(args.source_token_env)
    if not source_token:
        raise ValueError(f"Environment variable '{args.source_token_env}' not set or empty")
    
    target_token = os.getenv(args.target_token_env)
    if not target_token:
        raise ValueError(f"Environment variable '{args.target_token_env}' not set or empty")
    
    try:
        # Read repository mappings from input file
        repo_mappings = load_repositories_from_file(args.input_file)
        log_and_print("=== Starting Pull Request Migration ===")
        
        # Create GitHub clients
        source_client = create_github_client(args.source_url, source_token, args.source_cert_path)
        target_client = create_github_client(args.target_url, target_token, args.target_cert_path)
        
        # Set migration options
        options = {
            'pr_state': args.pr_state,
            'migrate_labels': not args.no_labels,
            'migrate_comments': not args.no_comments,
        }
        
        # Process each repository pair
        for source_repo, target_repo in repo_mappings:
            log_and_print("Processing repository pair:")
            log_and_print(f"Source: {source_repo} --- Target: {target_repo}")
            
            # Migrate PRs
            migrate_pull_requests(source_repo, target_repo, source_client, target_client, options)
            
            log_and_print(f"Completed PR migration for {source_repo} -> {target_repo}", "success")
        
        log_and_print("=== Pull Request Migration Completed Successfully ===", "success")
        
    except Exception as e:
        log_and_print(f"Fatal error during PR migration: {str(e)}", 'error')
        raise
    finally:
        if 'source_client' in locals():
            source_client.close()
        if 'target_client' in locals():
            target_client.close()

if __name__ == "__main__":
    main()
