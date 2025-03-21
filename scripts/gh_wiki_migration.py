import os
import csv
import subprocess
import stat
import time
import datetime
import sys
from github import Github
from github import Auth
from github.GithubException import GithubException
import argparse
import logging

# GitHub API base URLs
GH_SOURCE_BASE_URL = "https://api.github.com"
GH_TARGET_BASE_URL = "https://api.github.com"

# Global token variables
GH_SOURCE_TOKEN = None
GH_TARGET_TOKEN = None

# Global verification settings
GH_SOURCE_VERIFY = True
GH_TARGET_VERIFY = True

TEMP_DIR = "temp_wiki_migration"

# Input file delimiter
INPUT_FILE_DELIMITER = "::"

def load_repositories_from_file(repo_file_path):
    repos = []
    try:
        with open(repo_file_path, "r", encoding='utf-8-sig') as file:
            if repo_file_path.lower().endswith('.csv'):
                reader = csv.reader(file)
                for row in reader:
                    if row and not row[0].startswith('#'):
                        repos.append((row[0].strip(), row[1].strip()))
            else:
                for line in file:
                    line = line.strip()
                    if line and not line.startswith('#'):
                        parts = line.split(INPUT_FILE_DELIMITER)
                        source_repo = parts[0].strip()
                        target_repo = parts[1].strip()
                        repos.append((source_repo, target_repo))
        log_and_print(f"Successfully loaded {len(repos)} repository mappings")
        return repos
    except Exception as e:
        log_and_print(f"Error reading the file {repo_file_path}: {e}", "error")
        raise

def log_and_print(message, log_level='info'):
    RED = '\033[31m'
    GREEN = '\033[32m'
    ORANGE = '\033[38;5;214m'
    RESET = '\033[0m'
    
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
        print(f"{ORANGE}{log_datetime}: WARNING: {message}{RESET}")
    else:
        logging.info(f": {message}")
        print(f"{log_datetime}: INFO: {message}")

# Function to convert API URL to Git URL base
def convert_api_url_to_git_base(api_url):
    # Handle GitHub Enterprise Server URLs like 'https://github.example.com/api/v3'
    # or standard GitHub URLs like 'https://api.github.com'
    base_url = api_url.replace('/api/v3', '')
    base_url = base_url.replace('api.', '')
    # Remove protocol prefix and trailing slashes for constructing git URLs
    if '://' in base_url:
        base_url = base_url.split('://', 1)[1]
    return base_url.rstrip('/')
    
def create_github_client(base_url, token, verify=True):
    """Create a GitHub client with certificate validation."""
    try:
        github_client = Github(token, base_url=base_url, verify=verify)
        return github_client
    except Exception as e:
        log_and_print(f"Error creating GitHub client: {str(e)}", 'error')
        raise

def check_wiki_enabled(repo_full_name, github_client, is_source=True):
    """Check if wiki is enabled for the repository.
    
    Args:
        repo_full_name: Full name of the repository (owner/repo)
        github_client: GitHub client instance
        is_source: Whether this is a source repository (True) or target repository (False)
        
    Returns:
        bool: True if wiki is enabled, False otherwise
    """
    try:
        repo = github_client.get_repo(repo_full_name)
        has_wiki = repo.has_wiki
        repo_type = "Source" if is_source else "Target"
        
        if has_wiki:
            log_and_print(f"{repo_type} repository '{repo_full_name}' has wiki enabled", "success" if is_source else "info")
        else:
            log_and_print(f"{repo_type} repository '{repo_full_name}' does not have wiki enabled", "warning")
            
        return has_wiki
    except GithubException as e:
        log_and_print(f"Error checking wiki status for {repo_full_name}: {e}", "error")
        log_and_print(f"Repository '{repo_full_name}' may not exist or you may not have access to it", "error")
        return False
    except Exception as e:
        log_and_print(f"Unexpected error checking wiki status for {repo_full_name}: {e}", "error")
        return False

def enable_wiki(repo_full_name, github_client):
    """Enable wiki for the repository.
    
    Args:
        repo_full_name: Full name of the repository (owner/repo)
        github_client: GitHub client instance
        
    Returns:
        bool: True if wiki was enabled successfully, False otherwise
    """
    try:
        repo = github_client.get_repo(repo_full_name)
        if not repo.has_wiki:
            repo.edit(has_wiki=True)
            log_and_print(f"Successfully enabled wiki for repository '{repo_full_name}'", "success")
            return True
        return True  # Wiki was already enabled
    except GithubException as e:
        log_and_print(f"Error enabling wiki for {repo_full_name}: {e}", "error")
        return False
    except Exception as e:
        log_and_print(f"Unexpected error enabling wiki for {repo_full_name}: {e}", "error")
        return False

def initialize_wiki(wiki_path, target_repo, target_wiki_url):
    """Initialize the Wiki repository with a Home.md file."""
    original_dir = os.getcwd()
    try:
        os.chdir(wiki_path)

        # Create the Home.md file
        with open("Home.md", "w") as f:
            f.write("# Welcome to the Wiki\n\nThis Wiki was auto-created for migration.")

        # Add, commit, and push changes
        subprocess.run(["git", "init"], check=True, stderr=subprocess.PIPE, text=True)
        subprocess.run(["git", "config", "user.email", "wiki-migration@example.com"], check=True, stderr=subprocess.PIPE, text=True)
        subprocess.run(["git", "config", "user.name", "Wiki Migration Tool"], check=True, stderr=subprocess.PIPE, text=True)
        subprocess.run(["git", "add", "Home.md"], check=True)
        subprocess.run(["git", "commit", "-m", "Initialize Wiki"], check=True)
        subprocess.run(["git", "remote", "add", "origin", target_wiki_url], check=True, stderr=subprocess.PIPE, text=True)

        log_and_print("🚀 Pushing Wiki to GitHub...", "info")
        push_result = subprocess.run(["git", "push", "-u", "origin", "master"], capture_output=True, text=True)

        if push_result.returncode == 0:
            log_and_print(f"✅ Successfully initialized Wiki for {target_repo}", "success")
            return True
        else:
            log_and_print(f"❌ Failed to push Wiki: {push_result.stderr}", "error")
            return False
    finally:
        os.chdir(original_dir)

def clone_and_push_wiki(source_repo, target_repo, source_client, target_client):
    """Clone wiki from source and push to the target."""
    local_clone_path = os.path.join(TEMP_DIR, source_repo.replace("/", "_") + "_wiki")
    
    # Clean up existing directory before cloning
    if os.path.exists(local_clone_path):
        try:
            log_and_print(f"Cleaning up existing directory: {local_clone_path}")
            # Make directory writable before deletion
            for root, dirs, files in os.walk(local_clone_path):
                for dir in dirs:
                    os.chmod(os.path.join(root, dir), stat.S_IRWXU)
                for file in files:
                    os.chmod(os.path.join(root, file), stat.S_IRWXU)
            
            # Remove the directory in a platform-independent way
            import shutil
            shutil.rmtree(local_clone_path, ignore_errors=True)
            log_and_print(f"Successfully cleaned up directory: {local_clone_path}")
        except Exception as e:
            log_and_print(f"Error cleaning up existing directory {local_clone_path}: {e}", "warning")
    
    try:
        # Check if wiki is enabled on source repository
        if not check_wiki_enabled(source_repo, source_client, is_source=True):
            log_and_print(f"Wiki is not enabled on source repository '{source_repo}'. Skipping migration.", "warning")
            return False
            
        # Check if wiki is enabled on target repository, enable it if not
        if not check_wiki_enabled(target_repo, target_client, is_source=False):
            log_and_print(f"Wiki is not enabled on target repository '{target_repo}'. Attempting to enable it.", "warning")
            if not enable_wiki(target_repo, target_client):
                log_and_print(f"Failed to enable wiki on target repository '{target_repo}'. Skipping migration.", "error")
                return False
            log_and_print(f"Successfully enabled wiki on target repository '{target_repo}'.", "success")
        
        # Convert API URLs to git-compatible base URLs
        source_base = convert_api_url_to_git_base(GH_SOURCE_BASE_URL)
        target_base = convert_api_url_to_git_base(GH_TARGET_BASE_URL)
        
        # Construct authenticated URLs with tokens (with proper URL format)
        source_wiki_url = f"https://{GH_SOURCE_TOKEN}@{source_base}/{source_repo}.wiki.git"
        target_wiki_url = f"https://{GH_TARGET_TOKEN}@{target_base}/{target_repo}.wiki.git"
        
        # Log the URL with the token masked for security
        masked_url = source_wiki_url.replace(GH_SOURCE_TOKEN, "TOKEN_HIDDEN")
        log_and_print(f"Cloning wiki from {source_repo}")
        log_and_print(f"Using authenticated URL: {masked_url}")
        
        # Execute the clone command
        try:
            clone_result = subprocess.run(["git", "clone", source_wiki_url, local_clone_path], 
                          capture_output=True, text=True)  # Capture output instead of raising exception
            
            if clone_result.returncode != 0:
                # Check for specific error messages that indicate wiki is enabled but not initialized
                if "repository not found" in clone_result.stderr.lower() or "remote: Repository not found" in clone_result.stderr:
                    log_and_print(f"Wiki is enabled but not initialized on source repository '{source_repo}'. No wiki pages to migrate. Skipping.", "warning")
                    return False
                else:
                    log_and_print(f"Error cloning wiki repository: {clone_result.stderr}", "error")
                    raise subprocess.CalledProcessError(clone_result.returncode, clone_result.args, clone_result.stdout, clone_result.stderr)
        except Exception as e:
            if not isinstance(e, subprocess.CalledProcessError):
                log_and_print(f"Error cloning wiki repository: {str(e)}", "error")
            raise
        
        # Check if the wiki exists (directory not empty)
        if not os.path.exists(local_clone_path) or not os.listdir(local_clone_path):
            log_and_print(f"Wiki directory exists but contains no pages for {source_repo}. Skipping migration.", "warning")
            return False
        
        # Verify target repository exists and is accessible before pushing
        try:
            # Double-check that target repo exists and is accessible
            target_repo_obj = target_client.get_repo(target_repo)
            log_and_print(f"Verified target repository '{target_repo}' exists and is accessible", "success")
            
            # Ensure wiki is initialized in target repository
            if not target_repo_obj.has_wiki:
                log_and_print(f"Enabling wiki for target repository '{target_repo}'")
                target_repo_obj.edit(has_wiki=True)
                log_and_print(f"Wiki enabled for target repository '{target_repo}'")
                # Give GitHub more time to properly initialize the wiki
                log_and_print(f"Waiting for wiki initialization...")
                time.sleep(5)  # Increased wait time to ensure proper initialization
                # Verify wiki was actually enabled
                target_repo_obj = target_client.get_repo(target_repo)  # Refresh repo object
                if not target_repo_obj.has_wiki:
                    log_and_print(f"Failed to enable wiki for target repository '{target_repo}'", "error")
                    return False
                log_and_print(f"Wiki initialization confirmed for '{target_repo}'", "success")
        except GithubException as e:
            log_and_print(f"Error accessing target repository '{target_repo}': {e}", "error")
            log_and_print(f"Please verify that the target repository exists and your token has appropriate permissions", "error")
            return False
            
        # Push to target repository
        log_and_print(f"Pushing wiki to {target_repo}")
        os.chdir(local_clone_path)
        log_and_print(f"Using authenticated URL for target repository...")
        # Add remote and push in a more secure way
        try:
            subprocess.run(["git", "remote", "add", "target", target_wiki_url], 
                          check=True, stderr=subprocess.PIPE, 
                          text=True)
            
            # Get default branch name instead of assuming 'master'
            branch_result = subprocess.run(["git", "branch", "--show-current"], capture_output=True, text=True)
            default_branch = branch_result.stdout.strip() or "master"  # Fallback to master if empty
            
            # Only attempt to initialize if we suspect the wiki doesn't exist yet
            try:
                # Check if the push will likely fail due to non-existent wiki
                test_result = subprocess.run(["git", "ls-remote", target_wiki_url], capture_output=True, text=True)
                
                # If we can't find the remote, initialize the wiki
                if test_result.returncode != 0:
                    log_and_print(f"Target wiki doesn't exist. Attempting to initialize it...", "info")
                    init_wiki_path = os.path.join(TEMP_DIR, f"{target_repo.replace('/', '_')}_wiki_init")
                    
                    # Clean up any existing directory
                    if os.path.exists(init_wiki_path):
                        import shutil
                        shutil.rmtree(init_wiki_path, ignore_errors=True)
                    
                    os.makedirs(init_wiki_path, exist_ok=True)
                    
                    if initialize_wiki(init_wiki_path, target_repo, target_wiki_url):
                        log_and_print(f"Successfully initialized wiki for target repository '{target_repo}'", "success")
                        time.sleep(3)  # Give GitHub time to process
                    
                    # Clean up in the same scope where it was created
                    if os.path.exists(init_wiki_path):
                        shutil.rmtree(init_wiki_path, ignore_errors=True)
            except Exception as e:
                log_and_print(f"Warning: Could not check or initialize wiki: {str(e)}", "warning")
            
            # Now attempt the git push with better error handling
            log_and_print(f"Pushing wiki content to target repository...")
            result = subprocess.run(["git", "push", "target", default_branch], capture_output=True, text=True)
            
            if result.returncode != 0:
                error_msg = result.stderr
                
                if "Repository not found" in error_msg:
                    log_and_print(f"The target wiki repository was not found. This usually means the wiki hasn't been properly initialized.", "error")
                    log_and_print(f"Try manually creating a wiki page in the target repository first, then run this migration again.", "error")
                else:
                    log_and_print(f"Please verify that the target repository exists and wiki is enabled", "error")
                return False
            else:
                log_and_print(f"Successfully migrated wiki for {source_repo} to {target_repo}", "success")
                return True
        except Exception as e:
            log_and_print(f"Error pushing to target repository: {str(e)}", "error")
            raise
    
    except subprocess.CalledProcessError as e:
        log_and_print(f"Error during migration for {source_repo}: {e}", "error")
    except Exception as e:
        log_and_print(f"Unexpected error: {str(e)}", "error")
    finally:
        # Change back to original directory and clean up
        os.chdir(os.path.dirname(os.path.abspath(__file__)))
        if os.path.exists(local_clone_path):
            try:
                # Make directory writable before deletion
                for root, dirs, files in os.walk(local_clone_path):
                    for dir in dirs:
                        os.chmod(os.path.join(root, dir), stat.S_IRWXU)
                    for file in files:
                        os.chmod(os.path.join(root, file), stat.S_IRWXU)
                
                # Remove the directory in a platform-independent way
                import shutil
                shutil.rmtree(local_clone_path, ignore_errors=True)
            except Exception as e:
                log_and_print(f"Error cleaning up {local_clone_path}: {e}", "warning")

def main():
    """Main function to manage wiki migration."""
    global GH_SOURCE_TOKEN, GH_TARGET_TOKEN, GH_SOURCE_BASE_URL, GH_TARGET_BASE_URL
    global TEMP_DIR, GH_SOURCE_VERIFY, GH_TARGET_VERIFY
    
    # Setup argument parser for command-line flags
    parser = argparse.ArgumentParser(description="Migrate GitHub wikis between repositories")
    parser.add_argument('-r', '--repo_file', type=str, required=True, help="Path to the CSV file containing list of repositories")
    parser.add_argument('-o', '--output_folder', type=str, default='./output', help="Path to the folder where the migration summary will be saved (default: './output').")
    parser.add_argument('-st', '--source_token_env', type=str, required=True, help="Environment variable name for Source GitHub personal access token")
    parser.add_argument('-dt', '--target_token_env', type=str, required=True, help="Environment variable name for Target GitHub personal access token")
    parser.add_argument('-sc', '--source_cert_path', type=str, help="Path/location with filename of the Source GHES Certificate")
    parser.add_argument('-tc', '--target_cert_path', type=str, help="Path/location with filename of the Target GHEC Certificate")
    parser.add_argument('-su', '--source_url', type=str, default=GH_SOURCE_BASE_URL, help=f"Source GitHub base URL (default: {GH_SOURCE_BASE_URL})")
    parser.add_argument('-tu', '--target_url', type=str, default=GH_TARGET_BASE_URL, help=f"Target GitHub base URL (default: {GH_TARGET_BASE_URL})")
    parser.add_argument('--temp_dir', type=str, default=TEMP_DIR, help=f"Temporary directory for wiki cloning (default: {TEMP_DIR})")
    
    args = parser.parse_args()
    
    # Set global variables from arguments
    GH_SOURCE_BASE_URL = args.source_url
    GH_TARGET_BASE_URL = args.target_url
    TEMP_DIR = args.temp_dir
    
    # Configure SSL verification
    GH_SOURCE_VERIFY = args.source_cert_path if args.source_cert_path else True
    GH_TARGET_VERIFY = args.target_cert_path if args.target_cert_path else True
    
    # Get GitHub tokens from environment variables
    GH_SOURCE_TOKEN = os.getenv(args.source_token_env)
    if not GH_SOURCE_TOKEN:
        raise ValueError(f"Environment variable '{args.source_token_env}' not set or empty")
    
    GH_TARGET_TOKEN = os.getenv(args.target_token_env)
    if not GH_TARGET_TOKEN:
        raise ValueError(f"Environment variable '{args.target_token_env}' not set or empty")
    
    # Get input file path and create output directory
    input_file_path = args.repo_file
    output_log_folder = args.output_folder
    
    # Extract the base filename without the extension
    base_filename = os.path.splitext(os.path.basename(input_file_path))[0]
    
    # Get current datetime for log file
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')
    
    # Log file name 
    migration_log_file = f"{output_log_folder}/LOG_WikiMigration_{base_filename}_{current_datetime}.log"
    
    # Create output directory if it doesn't exist
    if not os.path.exists(output_log_folder):
        os.makedirs(output_log_folder)
    
    # Set up the logger
    logging.basicConfig(
        filename=migration_log_file,
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )
    
    log_and_print(f"Wiki migration started - Input file: {input_file_path}")
    
    # Create temporary directory if it doesn't exist
    if not os.path.exists(TEMP_DIR):
        os.makedirs(TEMP_DIR)
    
    try:
        # Read repository mappings from the input file
        repo_mappings = load_repositories_from_file(input_file_path)
        
        # Initialize success and error counters
        successful_migrations = 0
        failed_migrations = 0
        
        log_and_print("=== Starting Wiki Migration ===")
        
        # Create GitHub clients
        source_client = create_github_client(GH_SOURCE_BASE_URL, GH_SOURCE_TOKEN, GH_SOURCE_VERIFY)
        target_client = create_github_client(GH_TARGET_BASE_URL, GH_TARGET_TOKEN, GH_TARGET_VERIFY)
        
        # Process each repository
        for source_repo, target_repo in repo_mappings:
            log_and_print(f"Processing repository: {source_repo} -> {target_repo}")
            
            try:
                if clone_and_push_wiki(source_repo, target_repo, source_client, target_client):
                    successful_migrations += 1
                else:
                    failed_migrations += 1
            except Exception as e:
                log_and_print(f"Failed to migrate wiki for {source_repo}: {e}", "error")
                failed_migrations += 1
        
        # Migration summary
        log_and_print("=== Wiki Migration Summary ===")
        log_and_print(f"Total repositories processed: {len(repo_mappings)}")
        log_and_print(f"Successful migrations: {successful_migrations}", "success")
        if failed_migrations > 0:
            log_and_print(f"Failed migrations: {failed_migrations}", "error")
        
        log_and_print("Migration completed.")
    
    except Exception as e:
        log_and_print(f"Fatal error during migration: {str(e)}", "error")
        raise
    finally:
        # Cleanup
        if os.path.exists(TEMP_DIR):
            try:
                # Remove directory in a platform-independent way
                import shutil
                shutil.rmtree(TEMP_DIR, ignore_errors=True)
                log_and_print(f"Temporary directory {TEMP_DIR} removed")
            except Exception as e:
                log_and_print(f"Failed to remove temporary directory {TEMP_DIR}: {e}", "warning")

if __name__ == "__main__":
    main()