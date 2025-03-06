#!/usr/bin/env python3
"""
GitHub Release Migration Utility

This script migrates all releases from source repositories to target repositories.
It preserves release metadata such as name, body, tag name, draft status, and prerelease status.
It also downloads and re-uploads any release assets.

Usage:
    python gh_release_migration.py -r <repo_file> -o <output_folder> -st <source_token_env> -dt <target_token_env> [-sc <source_cert_path>] [-tc <target_cert_path>] 

Arguments:
    -r, --repo_file: Path to the file containing repository mappings (source::target format)
    -o, --output_folder: Path to the folder where logs will be saved
    -st, --source_token_env: Environment variable name for the source GitHub token
    -dt, --target_token_env: Environment variable name for the target GitHub token
    -sc, --source_cert_path: Optional path to the source GitHub certificate
    -tc, --target_cert_path: Optional path to the target GitHub certificate
"""

import os
import sys
import json
import time
import csv
import logging
import tempfile
import argparse
import warnings
import urllib3
import requests
import datetime
from github import Github
from github import Auth
from github.GithubException import GithubException

# Disable InsecureRequestWarning messages
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
# Suppress all warnings
warnings.filterwarnings("ignore", category=urllib3.exceptions.InsecureRequestWarning)
# Suppress all warnings from requests package
requests.packages.urllib3.disable_warnings(requests.packages.urllib3.exceptions.InsecureRequestWarning)

def print_separator_with_repo_name(repo_name, phase="...Starting Migration...", total_length=100, counter=None):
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

def extract_org_and_repo(repo_str):
    """Extract organization and repository name from a full repository name."""
    parts = repo_str.split('/')
    if len(parts) != 2:
        raise ValueError(f"Invalid repository format: {repo_str}. Expected format: 'org/repo'")
    return parts[0], parts[1]

def write_migration_summary(migration_summary_file_path, source_github_repo_name, target_github_repo_name, 
                           total_releases, migrated_releases, failed_releases):
    """Write migration summary to a CSV file."""
    file_exists = os.path.isfile(migration_summary_file_path)

    with open(migration_summary_file_path, mode='a', newline='') as csv_file:
        fieldnames = ['source_github_repo_name', 'target_github_repo_name', 'total_releases', 
                     'migrated_releases', 'failed_releases', 'migration_status']
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)

        if not file_exists:
            writer.writeheader()

        migration_status = "success" if failed_releases == 0 else "partial" if migrated_releases > 0 else "failed"
        
        writer.writerow({
            'source_github_repo_name': source_github_repo_name,
            'target_github_repo_name': target_github_repo_name,
            'total_releases': total_releases,
            'migrated_releases': migrated_releases,
            'failed_releases': failed_releases,
            'migration_status': migration_status
        })

def migrate_assets(source_release, target_release):
    """Migrate assets from source release to target release."""
    assets = list(source_release.get_assets())
    log_and_print(f"...Found {len(assets)} assets to migrate...")
    
    for asset in assets:
        log_and_print(f"...Migrating asset: {asset.name}...")
        log_and_print(f"...Asset details - Size: {asset.size}, Content type: {asset.content_type}, URL: {asset.url}")
        
        # Create a temporary file to store the asset content
        with tempfile.NamedTemporaryFile(delete=False) as temp_file:
            temp_file_path = temp_file.name
            log_and_print(f"...Created temporary file: {temp_file_path}")
            
            # Download the asset content
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", urllib3.exceptions.InsecureRequestWarning)
                    
                    # Get asset content
                    response = requests.get(asset.browser_download_url, stream=True, verify=False)
                    response.raise_for_status()
                    
                    # Write content to temporary file
                    for chunk in response.iter_content(chunk_size=8192):
                        if chunk:
                            temp_file.write(chunk)
                    
                    # Flush and close the file
                    temp_file.flush()
                
                # Check if the file is empty
                file_size = os.path.getsize(temp_file_path)
                log_and_print(f"...Downloaded asset to {temp_file_path}, Size: {file_size} bytes")
                
                if file_size == 0:
                    log_and_print(f"...Warning: Downloaded asset file is empty. Skipping upload.", "warning")
                    continue
                
                # Try to upload the asset
                try:
                    # Upload the asset to the target release
                    log_and_print(f"...Uploading asset with name: {asset.name}, label: {asset.label}, content type: {asset.content_type}")
                    
                    # Try with original content type first
                    target_release.upload_asset(
                        path=temp_file_path,
                        label=asset.label,
                        content_type=asset.content_type,
                        name=asset.name
                    )
                    log_and_print(f"...Successfully migrated asset: {asset.name}.")
                    
                except AssertionError as ae:
                    # Check if the asset was actually uploaded despite the AssertionError
                    log_and_print(f"...Encountered AssertionError during upload. This is often a GitHub API issue but the asset may still have been uploaded.", "warning")
                    
                    # GitHub API sometimes returns errors even when the upload succeeded
                    # So we'll do multiple checks with delays
                    asset_found = False
                    for check_attempt in range(3):
                        time.sleep(2)  # Give GitHub API some time to process
                        try:
                            target_assets = list(target_release.get_assets())
                            target_asset_names = [a.name for a in target_assets]
                            
                            if asset.name in target_asset_names:
                                log_and_print(f"...Asset {asset.name} was uploaded successfully despite AssertionError.")
                                asset_found = True
                                break
                        except Exception as check_error:
                            log_and_print(f"...Error checking if asset was uploaded (attempt {check_attempt+1}/3): {str(check_error)}", "warning")
                    
                    if not asset_found:
                        # Try with a generic content type
                        log_and_print(f"...Asset not found in target release. Trying with generic content type...")
                        
                        try:
                            target_release.upload_asset(
                                path=temp_file_path,
                                label=asset.label,
                                content_type="application/octet-stream",  # Force generic content type
                                name=asset.name
                            )
                            log_and_print(f"...Successfully migrated asset: {asset.name} using generic content type.")
                        except Exception as alt_error:
                            error_type = type(alt_error).__name__
                            error_message = str(alt_error) if str(alt_error) else "No error message provided"
                            log_and_print(f"...Alternative upload attempt with generic content type encountered an error: {error_type} - {error_message}", "warning")
                            
                            # Check again if the asset was uploaded despite the error
                            # GitHub API sometimes returns errors even when the upload succeeded
                            # So we'll do multiple checks with delays
                            asset_found = False
                            for check_attempt in range(3):
                                time.sleep(2)  # Give GitHub API some time to process
                                try:
                                    target_assets = list(target_release.get_assets())
                                    target_asset_names = [a.name for a in target_assets]
                                    
                                    if asset.name in target_asset_names:
                                        log_and_print(f"...Asset {asset.name} appears to have been uploaded successfully despite errors.")
                                        asset_found = True
                                        break
                                except Exception as check_error:
                                    log_and_print(f"...Error checking if asset was uploaded (attempt {check_attempt+1}/3): {str(check_error)}", "warning")
                            
                            if not asset_found:
                                log_and_print(f"...Could not verify if asset {asset.name} was uploaded. Please check the target repository manually.", "warning")
                
                except Exception as e:
                    error_type = type(e).__name__
                    error_message = str(e) if str(e) else "No error message provided"
                    log_and_print(f"...Error migrating asset: {error_type} - {error_message}", "error")
            
            except Exception as e:
                error_type = type(e).__name__
                error_message = str(e) if str(e) else "No error message provided"
                log_and_print(f"...Error downloading asset: {error_type} - {error_message}", "error")
            
            finally:
                # Clean up temporary file with a delay to ensure it's not in use
                if os.path.exists(temp_file_path):
                    try:
                        # Try to close any open file handles
                        temp_file.close()
                        # Add a small delay to ensure file is not in use
                        time.sleep(1)
                        os.unlink(temp_file_path)
                        log_and_print(f"...Removed temporary file: {temp_file_path}")
                    except Exception as e:
                        log_and_print(f"...Error removing temporary file: {str(e)}", "warning")
                        # Schedule file for deletion on reboot (Windows only)
                        try:
                            if os.name == 'nt':  # Windows
                                import ctypes
                                MOVEFILE_DELAY_UNTIL_REBOOT = 4
                                ctypes.windll.kernel32.MoveFileExW(temp_file_path, None, MOVEFILE_DELAY_UNTIL_REBOOT)
                                log_and_print(f"...Scheduled temporary file for deletion on reboot: {temp_file_path}")
                        except Exception as del_error:
                            log_and_print(f"...Could not schedule file for deletion: {str(del_error)}", "warning")

def migrate_releases(source_repo_name, target_repo_name, gh_source, gh_target, source_token, target_token):
    """Migrate all releases from source repository to target repository."""
    log_and_print(f"...Starting release migration from {source_repo_name} to {target_repo_name}...")
    
    try:
        # Get source and target repository objects
        source_repo = gh_source.get_repo(source_repo_name)
        target_repo = gh_target.get_repo(target_repo_name)
        
        # Get all releases from source repository
        source_releases = list(source_repo.get_releases())
        total_releases = len(source_releases)
        
        if total_releases == 0:
            log_and_print(f"...No releases found in source repository {source_repo_name}.")
            return 0, 0, 0
        
        log_and_print(f"...Found {total_releases} releases in source repository {source_repo_name}.")
        
        # Track migration statistics
        migrated_releases = 0
        failed_releases = 0
        
        r_count = 1
        # Process each release
        for release in source_releases:
            try:
                log_and_print(f"...Migrating release {r_count} of {total_releases}: [ {release.title} (tag: {release.tag_name}) ]...")
                
                # Check if release with this tag already exists in target
                target_releases = list(target_repo.get_releases())
                existing_tags = [r.tag_name for r in target_releases]
                
                if release.tag_name in existing_tags:
                    log_and_print(f"...Release with tag {release.tag_name} already exists in target repository. Skipping.")
                    migrated_releases += 1
                    r_count += 1
                    continue
                
                # Create the release in target repository
                target_release = target_repo.create_git_release(
                    tag=release.tag_name,
                    name=release.title,
                    message=release.body,
                    draft=release.draft,
                    prerelease=release.prerelease
                )
                
                # Migrate assets if any
                migrate_assets(release, target_release)
                
                log_and_print(f"...Successfully migrated release: {release.title}.", "success")
                migrated_releases += 1
                
            except Exception as release_error:
                log_and_print(f"...Error migrating release {release.title}: {str(release_error)}", "error")
                failed_releases += 1

            r_count += 1
        
        return total_releases, migrated_releases, failed_releases
        
    except Exception as e:
        log_and_print(f"...Error during release migration: {str(e)}", "error")
        return 0, 0, 0

def main():
    """Main function to orchestrate the release migration process."""
    # Setup argument parser for command-line flags
    parser = argparse.ArgumentParser(description="Process GitHub repository release migration")
    parser.add_argument('-r', '--repo_file', type=str, required=True, help="Path to the file containing list of repositories")
    parser.add_argument('-o', '--output_folder', type=str, default='./output', help="Path to the folder where the migration summary will be saved (default: './output').")
    parser.add_argument('-st', '--source_token_env', type=str, required=True, help="Environment variable name for Source GitHub personal access token")
    parser.add_argument('-dt', '--target_token_env', type=str, required=True, help="Environment variable name for Destination GitHub personal access token")
    parser.add_argument('-sc', '--source_cert_path', type=str, help="Path/location with filename of the Source GHES Certificate")
    parser.add_argument('-tc', '--target_cert_path', type=str, help="Path/location with filename of the Target GHEC Certificate")
    args = parser.parse_args()
    
    # Get the migration input filename from the argument
    input_file_path = args.repo_file
    output_log_folder = args.output_folder
    
    # Extract the base filename without the extension
    base_filename = os.path.splitext(os.path.basename(input_file_path))[0]
    
    # Migration summary details file 
    migration_summary_file_path = f"{output_log_folder}/RELEASE_STATUS_{base_filename}_{datetime.datetime.now().strftime('%d%b%Y_%H%M')}.csv"
    
    # Extract the directory part of the path
    summary_file_directory = os.path.dirname(migration_summary_file_path)
    
    # Check if the directory exists, and if not, create it
    if not os.path.exists(summary_file_directory):
        os.makedirs(summary_file_directory)
    
    # Check if the file already exists, and if so, delete it
    if os.path.exists(migration_summary_file_path):
        os.remove(migration_summary_file_path)
    
    # Retrieve GitHub tokens from the specified environment variables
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
        # Suppress all warnings during GitHub client initialization
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            gh_source = Github(base_url=f"{GH_SOURCE_BASE_API_URL}", auth=Auth.Token(str(source_token)), verify=SOURCE_VERIFY_SSL)
            gh_target = Github(base_url=f"{GH_TARGET_BASE_API_URL}", auth=Auth.Token(str(destination_token)), verify=TARGET_VERIFY_SSL)
    except Exception as e:
        log_and_print(f"Error initializing GitHub clients: {str(e)}", "error")
        raise
    
    # Log file name 
    migration_log_file = f"{output_log_folder}/RELEASE_LOG_{base_filename}_{datetime.datetime.now().strftime('%d%b%Y_%H%M')}.log"
    
    # Extract the directory part of the path
    log_directory = os.path.dirname(migration_log_file)
    
    # Check if the directory exists, and if not, create it
    if not os.path.exists(log_directory):
        os.makedirs(log_directory)
    
    # Set up the logger
    logging.basicConfig(
        filename=f"{migration_log_file}",
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )

    log_and_print(f"...Release migration repositories input file path = {input_file_path}")
    log_and_print(f"...Output log file path = {migration_log_file}")
    # Read repository mappings from the input file
    repo_mappings = load_repositories_from_file(input_file_path, INPUT_FILE_DELIMITER)
    
    if not repo_mappings:
        log_and_print(f"*** No repositories found in the input file {input_file_path}.", "error")
        return
    
    count = 1
    for source_org_repo_name, target_org_repo_name in repo_mappings:
        print_separator_with_repo_name(source_org_repo_name, phase="Starting release migration", counter=count)
        
        try:
            # Migrate releases from source to target
            total_releases, migrated_releases, failed_releases = migrate_releases(
                source_org_repo_name,
                target_org_repo_name,
                gh_source,
                gh_target,
                source_token,
                destination_token
            )
            
            # Write migration summary
            write_migration_summary(
                migration_summary_file_path,
                source_org_repo_name,
                target_org_repo_name,
                total_releases,
                migrated_releases,
                failed_releases
            )
            
            log_and_print(f"... END ({count})...Release migration completed for source repo '{source_org_repo_name}' to Target repo '{target_org_repo_name}' ...","success")
            log_and_print(f"...Total releases: {total_releases}, Migrated: {migrated_releases}, Failed: {failed_releases}","success")
            
        except Exception as e:
            log_and_print(f"...Error during release migration for {source_org_repo_name}: {str(e)}", "error")
            write_migration_summary(
                migration_summary_file_path,
                source_org_repo_name,
                target_org_repo_name,
                0, 0, 0
            )
        
        count += 1
        log_and_print(f"..........................................................................................................")
    
    log_and_print("*****************... Release Migration Process Completed... Review Status & log file... *****************")


if __name__ == "__main__":
    # Source GH Base GitHub URL
    GH_SOURCE_BASE_URL = "https://github.com"
    GH_SOURCE_BASE_API_URL = "https://api.github.com"
    
    # Target GH Base GitHub URL
    GH_TARGET_BASE_URL = "https://github.com"
    GH_TARGET_BASE_API_URL = "https://api.github.com"
    
    # Repository input file delimiter 
    INPUT_FILE_DELIMITER = "::"
    
    # Get the current date and time, and format it
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')
    
    # Global variables for SSL verification
    SOURCE_VERIFY_SSL = False
    TARGET_VERIFY_SSL = False
    
    main()
