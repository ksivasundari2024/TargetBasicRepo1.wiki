#!/usr/bin/env python3

import os
import sys
import re
import csv
import time
import logging
import argparse
import datetime
import subprocess
from pathlib import Path

# Global constants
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

# Visibility mapping from source to target
VISIBILITY_MAPPING = {
    'private': 'private',
    'internal': 'internal',
    'public': 'internal'  # Map public repos to internal in target
}

def log_and_print(message, log_level='info'):
    """Log and print messages with formatting based on log level.
    
    Args:
        message: The message to log and print
        log_level: The log level ('info', 'error', 'success', 'warning')
    """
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
    """Load repository mappings from a file."""
    repos = []
    try:
        with open(repo_file_path, "r", encoding='utf-8-sig') as file:
            for line in file:
                line = line.strip()
                if line and not line.startswith('#'):  # Skip empty lines and comments
                    parts = line.split(delimiter)
                    if len(parts) == 2:
                        source_repo, target_repo = parts
                        repos.append((source_repo.strip(), target_repo.strip()))
                    else:
                        log_and_print(f"Invalid line format: {line}", "warning")
    except Exception as e:
        log_and_print(f"Error reading the file {repo_file_path}: {e}", "error")
    return repos

def extract_org_and_repo(full_repo_name):
    """Extract organization and repository name from full repository name."""
    parts = full_repo_name.split('/')
    if len(parts) == 2:
        return parts[0], parts[1]
    else:
        log_and_print(f"Invalid repository format: {full_repo_name}", "error")
        return None, None

def check_and_delete_target_repo(target_repo):
    """Check if a target repository exists and delete it if it does.
    
    Args:
        target_repo: Target repository in format org/repo
        
    Returns:
        True if successfully deleted or didn't exist, False otherwise
    """
    try:
        # Extract org and repo name
        target_org, target_repo_name = target_repo.split("/")
        
        # Check if the repository exists
        cmd = ["gh", "repo", "view", target_repo, "--json", "name"]
        
        # Run the command
        result = subprocess.run(cmd, capture_output=True, text=True)
        
        # If the repository exists (return code is 0), delete it
        if result.returncode == 0:
            log_and_print(f"Target repository {target_repo} already exists and will be deleted", "warning")
            
            # Delete the repository
            delete_cmd = ["gh", "repo", "delete", target_repo, "--yes"]
            log_and_print(f"Delete Repo Command :[{delete_cmd}]", "info")
            delete_result = subprocess.run(delete_cmd, capture_output=True, text=True)
            
            if delete_result.returncode == 0:
                log_and_print(f"Successfully deleted target repository {target_repo}", "success")
                return True
            else:
                log_and_print(f"Failed to delete target repository {target_repo}: {delete_result.stderr}", "error")
                return False
        else:
            # Repository doesn't exist, no need to delete
            return True
    except Exception as e:
        log_and_print(f"Error checking/deleting target repository {target_repo}: {str(e)}", "error")
        return False

def run_gei_migration(source_repo, target_repo, visibility="auto", queue_only=True, force=False, lock_source_repo=False, ghes_api_url=None, skip_ssl_verification=False, aws_bucket_name=None, aws_access_key=None, aws_secret_key=None, aws_session_token=None, aws_region=None, source_token=None, target_token=None):
    """Run GitHub Enterprise Importer migration from source to target repository.
    
    Args:
        source_repo: Source repository in format org/repo
        target_repo: Target repository in format org/repo
        visibility: Target repository visibility (auto, public, private, internal)
        queue_only: If True, only queue the migration and don't wait for it to complete
        force: If True, delete the target repository if it already exists
        lock_source_repo: If True, lock the source repository during migration
        ghes_api_url: GitHub Enterprise Server API URL if using GHES as source
        skip_ssl_verification: Skip SSL verification for GHES with self-signed certificates
        aws_bucket_name: If using AWS, the name of the S3 bucket to upload data archives
        aws_access_key: If uploading to S3, the AWS access key
        aws_secret_key: If uploading to S3, the AWS secret key
        aws_session_token: If using AWS, the AWS session token
        aws_region: If using AWS, the AWS region
        source_token: Source GitHub personal access token
        target_token: Target GitHub personal access token
        
    Returns:
        Migration ID if successful, None if failed
    """
    try:
        source_org, source_repo_name = source_repo.split("/")
        target_org, target_repo_name = target_repo.split("/")
        
        # Check and delete target repository if force flag is set
        if force and not check_and_delete_target_repo(target_repo):
            return None
        
        # Construct the GEI migration command
        cmd = ["gh", "gei", "migrate-repo"]
        
        # Add GitHub tokens if provided
        if source_token:
            cmd.extend(["--github-source-pat", source_token])
            log_and_print("Using provided source PAT for authentication", "info")
            
        if target_token:
            cmd.extend(["--github-target-pat", target_token])
            log_and_print("Using provided target PAT for authentication", "info")
        
        # Source repository parameters
        cmd.extend(["--github-source-org", source_org])
        cmd.extend(["--source-repo", source_repo_name])
        
        # Target repository parameters
        cmd.extend(["--github-target-org", target_org])
        cmd.extend(["--target-repo", target_repo_name])
        
        # Handle visibility
        if visibility and visibility != "auto":
            cmd.extend(["--target-repo-visibility", visibility])
            log_and_print(f"Setting visibility for {target_repo} to {visibility}", "info")
        else:
            # Let GEI handle default visibility mapping
            log_and_print(f"Using default visibility mapping for {target_repo}", "info")
        
        # Add queue flag if needed
        if queue_only:
            cmd.append("--queue-only")
            
        # GHES-specific flags
        if ghes_api_url:
            # Using a GHES source
            log_and_print(f"Using GHES source at {ghes_api_url}", "info")
            cmd.extend(["--ghes-api-url", ghes_api_url])
            
            # Add SSL verification skip flag if set
            if skip_ssl_verification:
                cmd.append("--skip-ssl-verification")
                log_and_print("SSL verification for GHES is disabled", "info")
        
        # Add lock-source-repo flag if explicitly requested (disabled by default)
        if lock_source_repo:
            cmd.append("--lock-source-repo")
            log_and_print("Locking source repository during migration for data consistency", "info")
        
        # Add AWS blob storage parameters if provided
        if aws_bucket_name:
            cmd.extend(["--aws-bucket-name", aws_bucket_name])
            log_and_print(f"Using AWS S3 bucket: {aws_bucket_name}", "info")
            
        if aws_access_key:
            cmd.extend(["--aws-access-key", aws_access_key])
            
        if aws_secret_key:
            cmd.extend(["--aws-secret-key", aws_secret_key])
            
        if aws_session_token:
            cmd.extend(["--aws-session-token", aws_session_token])
            
        if aws_region:
            cmd.extend(["--aws-region", aws_region])
            log_and_print(f"Using AWS region: {aws_region}", "info")
        
        # Execute the GEI migration command
        log_and_print(f"Executing: {' '.join(cmd)}", "info")
        
        # The environment variables already contain the log directory configuration
        # Simply use the log directory specified in the environment variable
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=os.environ.get("GEI_LOG_DIR")  # We've already set this in main()
        )
        
        stdout, stderr = process.communicate()
        
        # Always log the full output for debugging
        log_and_print(f"Command output: {stdout}", "info")
        if stderr:
            log_and_print(f"Command stderr: {stderr}", "warning")
        
        if process.returncode != 0:
            log_and_print(f"Command failed with return code {process.returncode}", "error")
            
            # Check for common error patterns in the output
            if "already exists" in stdout or "already exists" in stderr:
                log_and_print(f"Target repository {target_repo} already exists. Consider adding a --force option or choosing a different name.", "error")
            elif "not found" in stdout or "not found" in stderr:
                log_and_print(f"Source repository {source_repo} not found. Check the repository name and your access permissions.", "error")
            elif "permission" in stdout or "permission" in stderr or "authorized" in stdout or "authorized" in stderr:
                log_and_print(f"Permission denied. Check that your GH_PAT token has the required permissions.", "error")
            else:
                # If we can't identify the specific error, show the full output
                log_and_print(f"Error output: {stdout}\n{stderr}", "error")
            return None
        
        # Extract migration ID using regex - look in both stdout and stderr
        match = re.search(r"\(ID: (.+)\)", stdout)
        if match:
            migration_id = match.group(1)
            log_and_print(f"Migration ID: {migration_id}", "success")
            return migration_id
        else:
            # Try an alternative pattern
            match = re.search(r"Migration ID: ([a-zA-Z0-9\-_]+)", stdout)
            if match:
                migration_id = match.group(1)
                log_and_print(f"Migration ID: {migration_id}", "success")
                return migration_id
            else:
                log_and_print("Could not find migration ID in command output", "error")
                log_and_print(f"Full stdout: {stdout}", "error")
                log_and_print(f"Full stderr: {stderr}", "error")
                return None
    except Exception as e:
        log_and_print(f"Error running migration for {source_repo} -> {target_repo}: {str(e)}", "error")
        return None

def wait_for_migration(migration_id):
    """Wait for a migration to complete and return success status."""
    if not migration_id:
        return False
    
    try:
        command = ["gh", "gei", "wait-for-migration", "--migration-id", migration_id]
        
        # Run the command in the log directory if set
        cwd = os.environ.get("GEI_LOG_DIR", None)
        result = subprocess.run(command, capture_output=True, text=True, cwd=cwd)
        
        # Print the output
        print(result.stdout)
        if result.stderr:
            print(result.stderr)
        
        # Check if the command was successful
        return result.returncode == 0
    except Exception as e:
        log_and_print(f"Error waiting for migration {migration_id}: {e}", "error")
        return False

def main():
    # Parse command line arguments
    parser = argparse.ArgumentParser(description="GitHub Enterprise Importer Migration Utility")
    parser.add_argument("-r", "--repo_file", type=str, required=True, help="Path to the file containing repository mappings (format: source-org/repo::target-org/repo)")
    parser.add_argument("-o", "--output_folder", type=str, default="./output", help="Path to the folder where migration logs will be saved (default: './output')")
    parser.add_argument("-v", "--visibility", type=str, choices=["public", "private", "internal", "auto"], default="auto", help="Default visibility for target repositories (default: auto = use visibility mapping)")
    parser.add_argument("--no-queue", action="store_true", help="Execute migrations immediately instead of queuing them")
    parser.add_argument("--enable-octoshift-logs", action="store_true", help="Enable detailed octoshift logs for debugging")
    parser.add_argument("--ghes_api_url", type=str, help="GitHub Enterprise Server API URL (e.g., https://github.example.com/api/v3) for GHES migrations")
    parser.add_argument("--skip-ssl-verification", action="store_true", help="Skip SSL verification for GHES with self-signed certificates")
    parser.add_argument("--force", action="store_true", help="Force migration even if target repository already exists (will delete existing target repository)")
    parser.add_argument("--lock-source-repo", action="store_true", help="Lock source repository during migration (prevents writes to the source repository)")
    # Add token environment variable parameters
    parser.add_argument('-st', '--source_token_env', type=str, help="Environment variable name for Source GitHub personal access token")
    parser.add_argument('-tt', '--target_token_env', type=str, help="Environment variable name for Destination GitHub personal access token")
    # Add AWS blob storage options
    parser.add_argument("--aws_bucket_name", type=str, help="If using AWS, the name of the S3 bucket to upload the data archives to")
    parser.add_argument("--aws_access_key", type=str, help="If uploading to S3, the AWS access key. If not provided, it will be read from AWS_ACCESS_KEY_ID environment variable")
    parser.add_argument("--aws_secret_key", type=str, help="If uploading to S3, the AWS secret key. If not provided, it will be read from AWS_SECRET_ACCESS_KEY environment variable")
    parser.add_argument("--aws_session_token", type=str, help="If using AWS, the AWS session token. If not provided, it will be read from AWS_SESSION_TOKEN environment variable")
    parser.add_argument("--aws_region", type=str, help="If using AWS, the AWS region. If not provided, it will be read from AWS_REGION environment variable")
    args = parser.parse_args()
    
    # Initialize variables for tokens
    source_token = None
    target_token = None
    
    # Handle token environment variables if specified
    if args.source_token_env:
        source_token = os.getenv(args.source_token_env)
        if not source_token:
            log_and_print(f"Environment variable '{args.source_token_env}' not set or empty", "error")
            sys.exit(1)
        log_and_print(f"Using source token from environment variable {args.source_token_env}", "info")
    
    if args.target_token_env:
        target_token = os.getenv(args.target_token_env)
        if not target_token:
            log_and_print(f"Environment variable '{args.target_token_env}' not set or empty", "error")
            sys.exit(1)
        log_and_print(f"Using target token from environment variable {args.target_token_env}", "info")
    
    # If no specific token environment variables were provided, check for GH_PAT and GH_SOURCE_PAT
    if not args.source_token_env and not args.target_token_env:
        # Check if GH_PAT environment variable is set
        if not os.environ.get("GH_PAT"):
            log_and_print("GH_PAT environment variable must be set to a valid GitHub Personal Access Token with the appropriate scopes.", "error")
            log_and_print("For more information see https://docs.github.com/en/migrations/using-github-enterprise-importer/preparing-to-migrate-with-github-enterprise-importer/managing-access-for-github-enterprise-importer#creating-a-personal-access-token-for-github-enterprise-importer", "error")
            sys.exit(1)
        else:
            log_and_print("GH_PAT environment variable is set and will be used to authenticate to GitHub.", "success")
            target_token = os.environ.get("GH_PAT")
            
            # Ensure GH_SOURCE_PAT is also set
            if not os.environ.get("GH_SOURCE_PAT"):
                # For GitHub.com -> GitHub.com migrations, GH_PAT can be used for both
                if not args.ghes_api_url:
                    os.environ["GH_SOURCE_PAT"] = os.environ.get("GH_PAT")
                    source_token = os.environ.get("GH_PAT")
                    log_and_print("GH_SOURCE_PAT not found. Using GH_PAT value for source authentication.", "info")
                else:
                    log_and_print("ERROR: When migrating from GHES, GH_SOURCE_PAT must be set to a valid GitHub Enterprise Server PAT.", "error")
                    sys.exit(1)
            else:
                source_token = os.environ.get("GH_SOURCE_PAT")
                if args.ghes_api_url:
                    log_and_print(f"GH_SOURCE_PAT will be used for GHES authentication at {args.ghes_api_url}", "success")
                else:
                    log_and_print("GH_SOURCE_PAT environment variable is set and will be used for source authentication.", "success")
    
    # Create output directory if it doesn't exist
    output_folder = Path(args.output_folder).resolve()  # Get absolute path
    output_folder.mkdir(parents=True, exist_ok=True)
    
    # Always set up the octoshift log directory to be the output folder
    # This ensures logs always go to the expected location
    octoshift_log_dir = str(output_folder)
    os.environ["GEI_LOG_DIR"] = octoshift_log_dir
    os.environ["OCTOSHIFT_LOG_DIR"] = octoshift_log_dir
    
    # Configure detailed octoshift logs if enabled
    if args.enable_octoshift_logs:
        # Enable verbose logging
        os.environ["GEI_LOG_LEVEL"] = "debug"
        os.environ["OCTOSHIFT_LOG"] = "1"
        os.environ["OCTOSHIFT_LOG_VERBOSE"] = "1"
        log_and_print(f"Enabled detailed octoshift logs in directory: {octoshift_log_dir}", "info")
    
    # Set up logging for our script (separate from octoshift logs)
    log_file = output_folder / f"GEI_migration_{CURRENT_DATETIME}.log"
    logging.basicConfig(
        filename=log_file,
        level=logging.INFO, 
        format='%(asctime)s - %(levelname)s - %(message)s'
    )
    
    # Load repository mappings
    repo_mappings = load_repositories_from_file(args.repo_file)
    if not repo_mappings:
        log_and_print("No valid repository mappings found in the input file.", "error")
        sys.exit(1)
    
    # Initialize counters and storage for migration IDs
    succeeded = 0
    failed = 0
    repo_migrations = {}
    
    # Queue all repository migrations
    log_and_print("=== Queuing repository migrations ===")
    for source_repo, target_repo in repo_mappings:
        log_and_print(f"Starting migration: {source_repo} -> {target_repo}")
        
        # Determine visibility based on settings
        visibility = args.visibility if args.visibility != "auto" else None
        
        # Start the migration with token
        migration_id = run_gei_migration(
            source_repo,
            target_repo,
            visibility=visibility,
            queue_only=not args.no_queue,
            force=args.force,
            lock_source_repo=args.lock_source_repo,
            ghes_api_url=args.ghes_api_url,
            skip_ssl_verification=args.skip_ssl_verification,
            aws_bucket_name=args.aws_bucket_name,
            aws_access_key=args.aws_access_key,
            aws_secret_key=args.aws_secret_key,
            aws_session_token=args.aws_session_token,
            aws_region=args.aws_region,
            source_token=source_token,
            target_token=target_token
        )
        if migration_id:
            repo_migrations[source_repo] = migration_id
            log_and_print(f"Successfully queued migration for {source_repo} -> {target_repo} (ID: {migration_id})", "success")
        else:
            log_and_print(f"Failed to queue migration for {source_repo} -> {target_repo}", "error")
    
    # Wait for all migrations to complete
    log_and_print("\n=== Waiting for all migrations to finish ===")
    for source_repo, migration_id in repo_migrations.items():
        print_migration_header(source_repo, "Waiting for Migration")
        if wait_for_migration(migration_id):
            succeeded += 1
            log_and_print(f"Migration for {source_repo} completed successfully", "success")
        else:
            failed += 1
            log_and_print(f"Migration for {source_repo} failed", "error")
    
    # Print summary
    log_and_print("\n=============== Summary ===============")
    log_and_print(f"Total number of successful migrations: {succeeded}")
    log_and_print(f"Total number of failed migrations: {failed}")
    
    # Write summary to CSV file
    summary_file = output_folder / f"migration_summary_{CURRENT_DATETIME}.csv"
    with open(summary_file, 'w', newline='') as csvfile:
        writer = csv.writer(csvfile)
        writer.writerow(['Repository', 'Migration ID', 'Status'])
        for source_repo, migration_id in repo_migrations.items():
            status = "Success" if migration_id in [repo_migrations[repo] for repo in repo_migrations if wait_for_migration(repo_migrations[repo])] else "Failed"
            writer.writerow([source_repo, migration_id, status])
    
    log_and_print(f"Migration summary saved to {summary_file}", "success")
    
    # Exit with appropriate code
    if failed > 0:
        sys.exit(1)
    else:
        sys.exit(0)

if __name__ == "__main__":
    main()