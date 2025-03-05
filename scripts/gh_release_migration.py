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
import csv
import time
import argparse
import datetime
import logging
import tempfile
import requests
from github import Github
from github import Auth
from github.GithubException import GithubException

def print_separator_with_repo_name(repo_name, phase="...Starting Release Migration...", total_length=200, counter=None):
    """Prints a separator line with a message for the repository, phase, and an optional counter."""
    counter_display = f"({counter})" if counter is not None else ""
    repo_display = f" {counter_display} ...{phase} for [{repo_name}] ... "
    num_equals = total_length - len(repo_display)
    left_equals = num_equals // 2
    right_equals = num_equals - left_equals
    log_and_print(f"\n{'=' * left_equals}{repo_display}{'=' * right_equals}\n")

def log_and_print(message, log_level='info'):
    """Write to log file & print to console simultaneously."""
    print(message)
    if log_level == 'info':
        logging.info(message)
    elif log_level == 'error':
        logging.error(message)
    elif log_level == 'warning':
        logging.warning(message)
    elif log_level == 'success':
        logging.info(f"SUCCESS: {message}")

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

def download_asset(asset_url, token, verify=False):
    """Download a release asset to a temporary file."""
    headers = {
        'Accept': 'application/octet-stream',
        'Authorization': f'token {token}'
    }
    
    response = requests.get(asset_url, headers=headers, verify=verify, stream=True)
    response.raise_for_status()
    
    temp_file = tempfile.NamedTemporaryFile(delete=False)
    try:
        for chunk in response.iter_content(chunk_size=8192):
            if chunk:
                temp_file.write(chunk)
        temp_file.close()
        return temp_file.name
    except Exception as e:
        temp_file.close()
        os.unlink(temp_file.name)
        raise e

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
        
        # Process each release
        for release in source_releases:
            try:
                log_and_print(f"...Migrating release: {release.title} (tag: {release.tag_name})...")
                
                # Check if release with this tag already exists in target
                target_releases = list(target_repo.get_releases())
                existing_tags = [r.tag_name for r in target_releases]
                
                if release.tag_name in existing_tags:
                    log_and_print(f"...Release with tag {release.tag_name} already exists in target repository. Skipping.")
                    migrated_releases += 1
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
                assets = list(release.get_assets())
                if assets:
                    log_and_print(f"...Found {len(assets)} assets to migrate...")
                    
                    for asset in assets:
                        try:
                            log_and_print(f"...Migrating asset: {asset.name}...")
                            
                            # Download the asset
                            temp_file_path = download_asset(asset.url, source_token, verify=SOURCE_VERIFY_SSL)
                            
                            try:
                                # Upload the asset to the target release
                                target_release.upload_asset(
                                    path=temp_file_path,
                                    label=asset.label,
                                    content_type=asset.content_type,
                                    name=asset.name
                                )
                                log_and_print(f"...Successfully migrated asset: {asset.name}.")
                            finally:
                                # Clean up temporary file
                                if os.path.exists(temp_file_path):
                                    os.unlink(temp_file_path)
                                    
                        except Exception as asset_error:
                            log_and_print(f"...Error migrating asset {asset.name}: {str(asset_error)}", "error")
                
                log_and_print(f"...Successfully migrated release: {release.title}.", "success")
                migrated_releases += 1
                
            except Exception as release_error:
                log_and_print(f"...Error migrating release {release.title}: {str(release_error)}", "error")
                failed_releases += 1
        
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
    migration_summary_file_path = f"{output_log_folder}/RELEASE_STATUS_{base_filename}_{current_datetime}.csv"
    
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
        gh_source = Github(base_url=f"{GH_SOURCE_BASE_API_URL}", auth=Auth.Token(str(source_token)), verify=SOURCE_VERIFY_SSL)
        gh_target = Github(base_url=f"{GH_TARGET_BASE_API_URL}", auth=Auth.Token(str(destination_token)), verify=TARGET_VERIFY_SSL)
    except Exception as e:
        log_and_print(f"Error initializing GitHub clients: {str(e)}", "error")
        raise
    
    # Log file name 
    migration_log_file = f"{output_log_folder}/RELEASE_LOG_{base_filename}_{current_datetime}.log"
    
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
            
            log_and_print(f"... END ({count})...Release migration completed for source repo '{source_org_repo_name}' to Target repo '{target_org_repo_name}' ...")
            log_and_print(f"...Total releases: {total_releases}, Migrated: {migrated_releases}, Failed: {failed_releases}")
            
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
