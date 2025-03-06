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
    """Log and print messages with formatting based on log level.
    
    Args:
        message: The message to log and print
        log_level: The log level ('info', 'error', 'success', 'warning')
    """
    RED = '\033[31m'
    GREEN = '\033[32m'
    YELLOW = '\033[33m'
    RESET = '\033[0m'
    
    ### Get the current datetime with seconds
    log_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M%S')
    
    ### Log the message to the file based on the log level
    if log_level == 'error':
        logging.error(f": {message}")
        print(f"{RED}{log_datetime}: {message} {RESET}") ### Print with red color
    elif log_level == 'success':
        logging.info(f": {message}")
        print(f"{GREEN}{log_datetime}: {message} {RESET}") ### Print with green color
    elif log_level == 'warning':
        logging.warning(f": {message}")
        print(f"{YELLOW}{log_datetime}: {message} {RESET}") ### Print with yellow color
    else:
        logging.info(f": {message}")
        print(f"{log_datetime}: {message}") ### Print with no color
    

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

def extract_attached_files_from_body(body):
    """Extract directly attached files from release body.
    
    GitHub allows users to attach files directly to releases through the UI.
    These files appear as links in the release body with various patterns.
    """
    if not body:
        return []
    
    log_and_print(f"...Checking for directly attached files in release body...")
    log_and_print(f"...Release body content: {body[:200]}..." if body else "...Release body is empty...")
    
    import re
    attached_files = []
    
    # Pattern for GitHub's direct attachment URLs
    direct_attach_pattern = r'\[([^\]]+)\]\(https://github\.com/[^/]+/[^/]+/files/\d+/[^\)]+\)'
    matches = re.findall(direct_attach_pattern, body)
    
    for filename, url in matches:
        attached_files.append({
            'name': filename,
            'url': url,
            'type': 'direct_attachment'
        })
        log_and_print(f"...Found directly attached file: {filename} at {url}")
    
    # Pattern for alternative attachment formats
    alt_pattern = r'\[([^\]]+)\]\((https?://[^\)]+)\)'
    alt_matches = re.findall(alt_pattern, body)
    
    for filename, url in alt_matches:
        # Skip if already added from direct pattern
        if any(af['url'] == url for af in attached_files):
            continue
            
        # Check if this looks like a file attachment
        has_extension = '.' in filename
        file_keywords = ['download', 'file', 'asset', 'attachment', 'binary', 'archive', 'document', 'report', 'log']
        has_file_keyword = any(keyword in filename.lower() for keyword in file_keywords)
        
        if has_extension or has_file_keyword:
            attached_files.append({
                'name': filename,
                'url': url,
                'type': 'alternative_attachment'
            })
            log_and_print(f"...Found alternative attached file: {filename} at {url}")
    
    # Pattern for bare URLs that look like file downloads
    bare_url_pattern = r'(https?://[^\s<>\"]+\.(?:zip|tar\.gz|jar|war|ear|exe|msi|dll|so|dylib|bin|iso|img|pdf|doc|docx|xls|xlsx|ppt|pptx|txt|log|json|xml|yaml|yml|md|csv|tsv|sql|sh|bat|ps1|py|js|java|c|cpp|h|cs|go|rb|php|html|css|sass|scss|less|ts|jsx|tsx))'
    bare_matches = re.findall(bare_url_pattern, body)
    
    for url in bare_matches:
        # Skip if already added
        if any(af['url'] == url for af in attached_files):
            continue
        
        # Extract filename from URL
        filename = url.split('/')[-1]
        attached_files.append({
            'name': filename,
            'url': url,
            'type': 'bare_url'
        })
        log_and_print(f"...Found bare URL file: {filename} at {url}")
    
    if not attached_files:
        log_and_print(f"...No attached files found in release body...")
    else:
        log_and_print(f"...Found a total of {len(attached_files)} attached files in release body...")
    
    return attached_files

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
    # Get all regular assets from the release
    try:
        assets = list(source_release.get_assets())
        log_and_print(f"...Found {len(assets)} regular assets to migrate...")
    except Exception as e:
        log_and_print(f"...Error getting assets: {str(e)}", "error")
        assets = []
    
    # Check for directly attached files in the release body
    attached_files = extract_attached_files_from_body(source_release.body)
    if attached_files:
        log_and_print(f"...Found {len(attached_files)} directly attached files in release body...")
        
    # Log all assets that will be migrated for debugging
    all_asset_names = [asset.name for asset in assets]
    log_and_print(f"...Regular assets to migrate: {', '.join(all_asset_names) if all_asset_names else 'None'}")
    
    attached_file_names = [af['name'] for af in attached_files]
    log_and_print(f"...Attached files to migrate: {', '.join(attached_file_names) if attached_file_names else 'None'}")
    
    for asset in assets:
        log_and_print(f"...Migrating asset: {asset.name}...")
        log_and_print(f"...Asset details - Size: {asset.size}, Content type: {asset.content_type}, URL: {asset.url}")
        
        # Check if asset already exists in target repository
        try:
            target_assets = list(target_release.get_assets())
            target_asset_names = [a.name for a in target_assets]
            
            if asset.name in target_asset_names:
                log_and_print(f"...Asset {asset.name} already exists in target repository. Skipping.", "success")
                continue
        except Exception as e:
            log_and_print(f"...Error checking existing assets in target repository: {str(e)}", "warning")
        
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
                
                # Try to upload the asset - with multiple retry attempts and content types
                # Create a function to verify if asset was uploaded
                def verify_asset_upload(max_attempts=8):
                    # For larger files, use longer wait times and more attempts
                    wait_time = 5  # Default wait time in seconds
                    if file_size > 1024 * 1024:  # If file is larger than 1MB
                        wait_time = 8  # Increase wait time for larger files
                    
                    log_and_print(f"...Verifying asset upload (up to {max_attempts} attempts with {wait_time}s wait time)")
                    
                    for attempt in range(max_attempts):
                        time.sleep(wait_time)  # Give GitHub API more time to process
                        try:
                            target_assets = list(target_release.get_assets())
                            target_asset_names = [a.name for a in target_assets]
                            
                            if asset.name in target_asset_names:
                                log_and_print(f"...Asset {asset.name} was verified successfully (attempt {attempt+1})")
                                return True
                            # Only log not found message once at the beginning
                            if attempt == 0:
                                log_and_print(f"...Asset {asset.name} not found, continuing verification for {max_attempts} attempts")
                        except Exception as verify_error:
                            log_and_print(f"...Error verifying asset upload (attempt {attempt+1}): {str(verify_error)}", "warning")
                    return False
                
                # Use curl as primary upload method on Windows for all files
                use_curl_first = False
                if os.name == 'nt':
                    log_and_print(f"...Using curl as primary upload method")
                    use_curl_first = True
                
                asset_uploaded = False
                
                # Try curl first for specific file types on Windows
                if use_curl_first and os.name == 'nt':
                    github_token = os.environ.get("TARGET_GH_TOKEN")
                    if github_token:
                        log_and_print(f"...Using curl as primary upload method for {asset.name}")
                        
                        # Define content types appropriate for the file
                        curl_content_types = ["application/octet-stream"]  # Default fallback
                        
                        # Select best content types based on file extension
                        if asset.name.lower().endswith('.tar.gz'):
                            curl_content_types = ["application/gzip", "application/x-gzip", "application/octet-stream"]
                        elif asset.name.lower().endswith('.gz'):
                            curl_content_types = ["application/gzip", "application/x-gzip", "application/octet-stream"]
                        elif asset.name.lower().endswith('.zip'):
                            curl_content_types = ["application/zip", "application/octet-stream"]
                        elif asset.name.lower().endswith('.jar'):
                            curl_content_types = ["application/java-archive", "application/octet-stream"]
                        
                        # Extract upload URL
                        upload_url = target_release.upload_url.split("{")[0]
                        
                        # Try curl with each content type
                        for curl_attempt, curl_content_type in enumerate(curl_content_types):
                            if asset_uploaded:
                                break
                                
                            try:
                                log_and_print(f"...Curl upload attempt {curl_attempt+1} with content type: {curl_content_type}")
                                import subprocess
                                
                                # Build curl command
                                curl_args = [
                                    "curl", 
                                    "-X", "POST",
                                    "-H", f"Authorization: token {github_token}",
                                    "-H", f"Content-Type: {curl_content_type}",
                                    "-H", "Accept: application/vnd.github.v3+json",
                                    "--data-binary", f"@{temp_file_path}",
                                    f"{upload_url}?name={asset.name}"
                                ]
                                
                                # Execute curl command
                                process = subprocess.run(curl_args, capture_output=True, text=True)
                                
                                if process.returncode == 0:
                                    log_and_print(f"...Curl upload completed, verifying...")
                                    
                                    # Use more verification attempts for curl uploads
                                    if verify_asset_upload(max_attempts=10):
                                        log_and_print(f"...Successfully migrated asset using curl", "success")
                                        asset_uploaded = True
                                        break
                                    
                            except Exception as curl_error:
                                log_and_print(f"...Error in curl attempt: {str(curl_error)[:100]}", "warning")
                
                # Only try GitHub API if curl wasn't used or didn't work
                if not asset_uploaded:
                    # Try multiple content types in sequence
                    content_types = [
                        asset.content_type,  # Original content type
                        "application/octet-stream",  # Generic binary
                        "text/plain",  # Text/plain
                        "application/gzip",  # For compressed files
                        "application/zip"  # For archives
                    ]
                    
                    for attempt, content_type in enumerate(content_types):
                        if asset_uploaded:
                            break
                            
                        try:
                            log_and_print(f"...GitHub API upload attempt {attempt+1} with content type: {content_type}")
                            target_release.upload_asset(
                                path=temp_file_path,
                                label=asset.label,
                                content_type=content_type,
                                name=asset.name
                            )
                            log_and_print(f"...Upload API call completed, verifying...")
                            
                            # Verify the upload
                            if verify_asset_upload():
                                log_and_print(f"...Successfully migrated asset via GitHub API with {content_type}", "success")
                                asset_uploaded = True
                                break
                            
                        except AssertionError as ae:
                            log_and_print(f"...Upload failed with content type: {content_type}, trying next method...", "warning")
                            # Quickly check if it succeeded despite the error
                            if verify_asset_upload():
                                log_and_print(f"...Asset upload succeeded despite error", "success")
                                asset_uploaded = True
                                break
                        
                        except Exception as e:
                            log_and_print(f"...Upload failed, trying next method...", "warning")
                            # Quickly check if it succeeded despite the error
                            if verify_asset_upload():
                                log_and_print(f"...Asset upload succeeded despite error", "success")
                                asset_uploaded = True
                                break
                

                
                # We've removed the curl fallback section since curl is now prioritized for known problematic file types
                
                if not asset_uploaded:
                    log_and_print(f"...Failed to upload asset {asset.name} after multiple attempts. Please check manually.", "error")
            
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

def migrate_releases(source_repo_name, target_repo_name, gh_source, gh_target, source_token, target_token, force_overwrite=False):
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
                existing_release = next((r for r in target_releases if r.tag_name == release.tag_name), None)
                
                if existing_release:
                    if force_overwrite:
                        log_and_print(f"...Release with tag {release.tag_name} already exists in target repository. Force flag enabled, deleting existing release.")
                        try:
                            existing_release.delete_release()
                            log_and_print(f"...Successfully deleted existing release with tag {release.tag_name}")
                        except Exception as delete_error:
                            log_and_print(f"...Error deleting existing release with tag {release.tag_name}: {str(delete_error)}", "error")
                            failed_releases += 1
                            r_count += 1
                            continue
                    else:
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
                
                # Migrate all assets (both regular and attached files)
                log_and_print(f"...Starting asset migration for release: {release.title}...")
                migrate_assets(release, target_release)
                
                # The attached files are now handled within the migrate_assets function
                # This section is kept for backward compatibility but is redundant
                attached_files = []
                if attached_files:
                    log_and_print(f"...Processing {len(attached_files)} directly attached files...")
                    for attached_file in attached_files:
                        try:
                            with tempfile.NamedTemporaryFile(delete=False) as temp_file:
                                temp_file_path = temp_file.name
                                log_and_print(f"...Created temporary file for attached file: {temp_file_path}")
                                
                                # Download the attached file
                                with warnings.catch_warnings():
                                    warnings.simplefilter("ignore", urllib3.exceptions.InsecureRequestWarning)
                                    
                                    # Get file content
                                    response = requests.get(attached_file['url'], stream=True, verify=False)
                                    response.raise_for_status()
                                    
                                    # Write content to temporary file
                                    for chunk in response.iter_content(chunk_size=8192):
                                        if chunk:
                                            temp_file.write(chunk)
                                    
                                    # Flush and close the file
                                    temp_file.flush()
                                
                                # Check if the file is empty
                                file_size = os.path.getsize(temp_file_path)
                                log_and_print(f"...Downloaded attached file to {temp_file_path}, Size: {file_size} bytes")
                                
                                if file_size == 0:
                                    log_and_print(f"...Warning: Downloaded attached file is empty. Skipping upload.", "warning")
                                    continue
                                
                                # Try to upload the attached file
                                try:
                                    # Try to determine content type based on file extension
                                    import mimetypes
                                    content_type = mimetypes.guess_type(attached_file['name'])[0] or "application/octet-stream"
                                    
                                    # Upload the attached file to the target release
                                    log_and_print(f"...Uploading attached file: {attached_file['name']}, content type: {content_type}")
                                    
                                    # Try with determined content type first
                                    target_release.upload_asset(
                                        path=temp_file_path,
                                        label=None,
                                        content_type=content_type,
                                        name=attached_file['name']
                                    )
                                    log_and_print(f"...Successfully migrated attached file: {attached_file['name']}.")
                                    
                                except Exception as e:
                                    error_type = type(e).__name__
                                    error_message = str(e) if str(e) else "No error message provided"
                                    log_and_print(f"...Error migrating attached file: {error_type} - {error_message}", "error")
                                    
                                    # Try with generic content type as fallback
                                    try:
                                        log_and_print(f"...Trying with generic content type...")
                                        target_release.upload_asset(
                                            path=temp_file_path,
                                            label=None,
                                            content_type="application/octet-stream",  # Force generic content type
                                            name=attached_file['name']
                                        )
                                        log_and_print(f"...Successfully migrated attached file: {attached_file['name']} using generic content type.")
                                    except Exception as alt_error:
                                        error_type = type(alt_error).__name__
                                        error_message = str(alt_error) if str(alt_error) else "No error message provided"
                                        log_and_print(f"...Alternative upload attempt with generic content type encountered an error: {error_type} - {error_message}", "warning")
                            
                            # Clean up temporary file
                            try:
                                if os.path.exists(temp_file_path):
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
                                    
                        except Exception as e:
                            error_type = type(e).__name__
                            error_message = str(e) if str(e) else "No error message provided"
                            log_and_print(f"...Error processing attached file {attached_file['name']}: {error_type} - {error_message}", "error")
                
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
    parser.add_argument('-f', '--force', action='store_true', help="Force overwrite of existing releases in target repository")
    args = parser.parse_args()
    
    # Get the migration input filename from the argument
    input_file_path = args.repo_file
    output_log_folder = args.output_folder
    force_overwrite = args.force
    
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
                destination_token,
                force_overwrite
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
