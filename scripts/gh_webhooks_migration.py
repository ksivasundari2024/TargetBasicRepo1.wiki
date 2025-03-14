#!/usr/bin/env python3
"""
GitHub Webhooks Migration Utility

This script migrates all webhooks from source repositories to target repositories.
It preserves webhook configurations including URLs, secrets, content types, and events.
It also supports domain name mapping for internal integrations.

Usage:
    python gh_webhooks_migration.py -r <repo_file> -o <output_folder> -st <source_token_env> -dt <target_token_env> [-sc <source_cert_path>] [-tc <target_cert_path>] [-d <delimiter>] [-dm <domain_mapping>]

Arguments:
    -r, --repo_file: Path to the file containing repository mappings (source::target format)
    -o, --output_folder: Path to the folder where logs will be saved
    -st, --source_token_env: Environment variable name for the source GitHub token
    -dt, --target_token_env: Environment variable name for the target GitHub token
    -sc, --source_cert_path: Optional path to the source GitHub certificate
    -tc, --target_cert_path: Optional path to the target GitHub certificate
    -d, --delimiter: Delimiter used in the input file (default: '::')
    -dm, --domain_mapping: Optional domain mapping in format 'source:target,source2:target2'
"""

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
GH_SOURCE_BASE_URL = "https://github.com"
GH_SOURCE_BASE_API_URL = "https://api.github.com"
GH_TARGET_BASE_URL = "https://github.com"
GH_TARGET_BASE_API_URL = "https://api.github.com"

# Repository input file delimiter
INPUT_FILE_DELIMITER = "::"

# Disable InsecureRequestWarning messages
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
# Suppress all warnings
warnings.filterwarnings("ignore", category=urllib3.exceptions.InsecureRequestWarning)
# Suppress all warnings from requests package
requests.packages.urllib3.disable_warnings(requests.packages.urllib3.exceptions.InsecureRequestWarning)

def print_migration_header(repo_name, phase="Starting Webhooks Migration", counter=None):
    """Prints a visually distinct header for repository webhooks migration steps."""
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
    print(f"  📦 Repository: {repo_display}")
    print(f"  🕒 Time: {timestamp}")
    print(f"{border}\n")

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

def log_and_print(message, log_level='info'):
    """Write to log file & same time print in console."""
    RED = '\033[31m'
    GREEN = '\033[32m'
    YELLOW = '\033[33m'
    RESET = '\033[0m'
    # Get the current datetime with seconds
    log_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M%S')
    # Log the message to the file based on the log level
    if log_level == 'error':
        logging.error(f": {message}")
        print(f"{RED}{log_datetime}: {message} {RESET}")  # Print the message to the console with the formatted datetime & color 
    elif log_level == 'success':
        logging.info(f": {message}")  
        print(f"{GREEN}{log_datetime}: {message} {RESET}")  # Print the message to the console with the formatted datetime & color
    elif log_level == 'warning':
        logging.warning(f": {message}")
        print(f"{YELLOW}{log_datetime}: {message} {RESET}") # Print with yellow color
    else:
        logging.info(f": {message}")
        print(f"{log_datetime}: {message}")  # Print the message to the console with the formatted datetime

def extract_org_and_repo(repo_str: str):
    """Split the string into org and repo name."""
    parts = repo_str.split('/')
    if len(parts) != 2:
        raise ValueError(f"Invalid repository format: {repo_str}. Expected format: 'org/repo'")
    return parts[0], parts[1]

def write_migration_summary(file_path, source_repo, target_repo, total_webhooks, migrated_webhooks, failed_webhooks, skipped_webhooks):
    """Write migration summary to CSV file."""
    file_exists = os.path.isfile(file_path)

    with open(file_path, mode='a', newline='') as csv_file:
        fieldnames = ['source_github_repo', 'target_github_repo', 'total_webhooks', 
                     'migrated_webhooks', 'failed_webhooks', 'skipped_webhooks']
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)

        if not file_exists:
            writer.writeheader()

        writer.writerow({
            'source_github_repo': source_repo,
            'target_github_repo': target_repo,
            'total_webhooks': total_webhooks,
            'migrated_webhooks': migrated_webhooks,
            'failed_webhooks': failed_webhooks,
            'skipped_webhooks': skipped_webhooks
        })

def get_webhook_config(webhook):
    """Extract webhook configuration in a format suitable for creating a new webhook."""
    config = {}
    
    # Common webhook config parameters
    if hasattr(webhook, 'config'):
        webhook_config = webhook.config
        
        # Extract relevant configuration parameters
        if hasattr(webhook_config, 'url'):
            config['url'] = webhook_config.url
        
        if hasattr(webhook_config, 'content_type'):
            config['content_type'] = webhook_config.content_type
            
        if hasattr(webhook_config, 'secret'):
            config['secret'] = webhook_config.secret
            
        if hasattr(webhook_config, 'insecure_ssl'):
            # Convert to string/int as expected by the API
            config['insecure_ssl'] = str(webhook_config.insecure_ssl)
    
    return config

def migrate_webhooks(gh_source, gh_target, source_repo_name, target_repo_name, domain_mapping=None):
    """Migrate webhooks from source repository to target repository."""
    log_and_print(f"...Starting webhooks migration from {source_repo_name} to {target_repo_name}")
    
    try:
        # Get source and target repository objects
        source_repo = gh_source.get_repo(source_repo_name)
        target_repo = gh_target.get_repo(target_repo_name)
        
        # Get all webhooks from source repository
        source_webhooks = list(source_repo.get_hooks())
        total_webhooks = len(source_webhooks)
        
        if total_webhooks == 0:
            log_and_print(f"...No webhooks found in source repository {source_repo_name}")
            return 0, 0, 0, 0
        
        log_and_print(f"...Found {total_webhooks} webhooks in source repository {source_repo_name}")
        
        migrated_count = 0
        failed_count = 0
        skipped_count = 0
        
        # Get existing webhooks in target repository to avoid duplicates
        existing_webhooks = {}
        for hook in target_repo.get_hooks():
            if hasattr(hook.config, 'url'):
                existing_webhooks[hook.config.url] = hook
        
        for webhook in source_webhooks:
            try:
                # Extract webhook details
                name = webhook.name  # Usually 'web' for standard webhooks
                config = get_webhook_config(webhook)
                events = webhook.events
                active = webhook.active
                
                if not config.get('url'):
                    log_and_print(f"...Skipping webhook without URL in {source_repo_name}", "error")
                    skipped_count += 1
                    continue
                
                # Apply domain mapping if provided
                if domain_mapping and config.get('url'):
                    for source_domain, target_domain in domain_mapping.items():
                        if source_domain in config['url']:
                            log_and_print(f"...Replacing domain {source_domain} with {target_domain} in webhook URL")
                            config['url'] = config['url'].replace(source_domain, target_domain)
                
                # Check if webhook already exists in target repo
                if config.get('url') in existing_webhooks:
                    log_and_print(f"...Webhook with URL {config['url']} already exists in target repository, skipping")
                    skipped_count += 1
                    continue
                
                log_and_print(f"...Creating webhook for events: {', '.join(events)}")
                
                # Create webhook in target repository
                target_repo.create_hook(
                    name=name,
                    config=config,
                    events=events,
                    active=active
                )
                
                log_and_print(f"...Successfully created webhook in target repository {target_repo_name}", "success")
                migrated_count += 1
                
            except Exception as e:
                log_and_print(f"...Error migrating webhook: {e}", "error")
                failed_count += 1
        
        # Final summary
        log_and_print(f"...Webhooks migration completed: {migrated_count}/{total_webhooks} successfully migrated", 
                     "success" if migrated_count == total_webhooks else "info")
        
        return total_webhooks, migrated_count, failed_count, skipped_count
    
    except Exception as e:
        log_and_print(f"...Error during webhook migration from {source_repo_name} to {target_repo_name}: {e}", "error")
        return 0, 0, 0, 0

def main():
    """Main function to orchestrate the webhooks migration process."""
    # Setup argument parser for command-line flags
    parser = argparse.ArgumentParser(description="Process GitHub webhooks migration between repositories")
    parser.add_argument('-r', '--repo_file', type=str, required=True, help="Path to the CSV file containing list of repositories")
    parser.add_argument('-o', '--output_folder', type=str, default='./output', help="Path to the folder where the migration summary will be saved (default: './output').")
    parser.add_argument('-st', '--source_token_env', type=str, required=True, help="Environment variable name for Source GitHub personal access token")
    parser.add_argument('-dt', '--target_token_env', type=str, required=True, help="Environment variable name for Destination GitHub personal access token")
    parser.add_argument('-sc', '--source_cert_path', type=str, help="Path/location with filename of the Source GHES Certificate")
    parser.add_argument('-tc', '--target_cert_path', type=str, help="Path/location with filename of the Target GHEC Certificate")
    parser.add_argument('-d', '--delimiter', type=str, default='::', help="Delimiter used in the input file (default: '::')")
    parser.add_argument('-dm', '--domain_mapping', type=str, help="Domain mapping in format 'source:target,source2:target2'")
    args = parser.parse_args()
    
    # Get the migration input filename from the argument
    input_file_path = args.repo_file
    output_log_folder = args.output_folder
    input_file_delimiter = args.delimiter
    
    # Parse domain mapping if provided
    domain_mapping = {}
    if args.domain_mapping:
        try:
            for mapping in args.domain_mapping.split(','):
                source_domain, target_domain = mapping.split(':')
                domain_mapping[source_domain.strip()] = target_domain.strip()
            log_and_print(f"...Domain mapping configured: {domain_mapping}")
        except Exception as e:
            log_and_print(f"...Error parsing domain mapping: {e}. Format should be 'source:target,source2:target2'", "error")
    
    # Extract the base filename without the extension
    base_filename = os.path.splitext(os.path.basename(input_file_path))[0]
    
    # Generate current datetime for filenames
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')
    
    # Migration summary details file
    migration_summary_file_path = f"{output_log_folder}/WEBHOOKS_STATUS_{base_filename}_{current_datetime}.csv"
    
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
    
    # GitHub API base URLs
    gh_source_base_api_url = "https://api.github.com"  # Default GitHub API URL
    gh_target_base_api_url = "https://api.github.com"  # Default GitHub API URL
    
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
    migration_log_file = f"{output_log_folder}/WEBHOOKS_LOG_{base_filename}_{current_datetime}.log"
    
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
    
    log_and_print(f"...Webhooks migration repositories input file path = {input_file_path}")
    
    # Read repository mappings from the input file
    repo_mappings = load_repositories_from_file(input_file_path, input_file_delimiter)
    
    if not repo_mappings:
        log_and_print(f"*** No repositories found in the input file {input_file_path}.", "error")
        return
    
    count = 1
    for source_org_repo_name, target_org_repo_name in repo_mappings:
        print_migration_header(source_org_repo_name, phase="Starting Webhooks Migration", counter=count)
        
        try:
            # Migrate webhooks from source to target repository
            total_webhooks, migrated_webhooks, failed_webhooks, skipped_webhooks = \
                migrate_webhooks(gh_source, gh_target, source_org_repo_name, target_org_repo_name, domain_mapping)
            
            # Write migration summary
            write_migration_summary(
                migration_summary_file_path,
                source_org_repo_name,
                target_org_repo_name,
                total_webhooks,
                migrated_webhooks,
                failed_webhooks,
                skipped_webhooks
            )
            
            log_and_print(f"... END ({count})...Webhooks migration completed for source repo '{source_org_repo_name}' to Target repo '{target_org_repo_name}' ...")
        except Exception as e:
            log_and_print(f"...Error while processing repository pair '{source_org_repo_name}' to '{target_org_repo_name}': {e}...", "error")
        
        count += 1
        log_and_print(f"..........................................................................................................")
    
    log_and_print("*****************... Webhooks Migration Process Completed... Review Status & log file... *****************", "success")

if __name__ == "__main__":
    main()
