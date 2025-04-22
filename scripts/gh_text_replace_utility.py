import os
import csv
import subprocess
import stat
import time
import datetime
import argparse
import logging
import warnings
import shutil
import tempfile
import re
from github import Github
from github import Auth
from github.GithubException import GithubException
from urllib3.exceptions import InsecureRequestWarning

# Suppress only the single InsecureRequestWarning from urllib3 needed
warnings.simplefilter('ignore', InsecureRequestWarning)

# Global GitHub URL configuration
DEFAULT_GITHUB_BASE_URL = "https://github.com"
DEFAULT_GITHUB_API_URL = "https://api.github.com"

# Initialize with defaults
GITHUB_BASE_URL = DEFAULT_GITHUB_BASE_URL
GITHUB_API_URL = DEFAULT_GITHUB_API_URL

def print_operation_header(repo_name, phase="Starting Operation", counter=None):
    """Prints a visually distinct header for repository operations."""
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

def load_repositories_from_file(repo_file_path, delimiter="::"):
    """Load repositories from a file with optional base branch."""
    repos = []
    try:
        with open(repo_file_path, "r", encoding='utf-8-sig') as file:
            for line in file:
                line = line.strip()
                if not line or line.startswith('#'):  # Skip empty lines and comments
                    continue
                    
                parts = line.split(delimiter)
                repo_path = parts[0]
                
                # Create full repository URL using the global base URL
                if not repo_path.startswith('http'):
                    repo_url = f"{GITHUB_BASE_URL}/{repo_path}.git"
                else:
                    repo_url = repo_path  # Already a full URL
                
                if len(parts) == 1:
                    repos.append((repo_url, None))  # No branch specified
                elif len(parts) >= 2:
                    repos.append((repo_url, parts[1]))  # Repository and branch
                    
        log_and_print(f"...Loaded {len(repos)} repositories from {repo_file_path} successfully repo_url: {repo_url}", "success")
    except Exception as e:
        log_and_print(f"...Error reading the file {repo_file_path}: {e}", "error")
    return repos

def write_operation_summary(summary_file_path, repo_name, branch_name, replaced_count, 
                          pr_url, status, error_message=None):
    """Write operation results to a CSV file for tracking."""
    file_exists = os.path.isfile(summary_file_path)

    with open(summary_file_path, mode='a', newline='') as csv_file:
        fieldnames = ['repo_name', 'branch_name', 'text_replaced_count', 
                     'pr_url', 'status', 'error_message', 'timestamp']
        writer = csv.DictWriter(csv_file, fieldnames=fieldnames)

        if not file_exists:
            writer.writeheader()

        writer.writerow({
            'repo_name': repo_name,
            'branch_name': branch_name,
            'text_replaced_count': replaced_count,
            'pr_url': pr_url,
            'status': status,
            'error_message': error_message,
            'timestamp': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        })

def log_and_print(message, log_level='info'):
    """Log message to file and print to console with appropriate formatting."""
    RED = '\033[31m'
    GREEN = '\033[32m'
    RESET = '\033[0m'
    
    # Get the current datetime with seconds
    log_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M%S')
    
    # Log the message to the file based on the log level
    if log_level == 'error':
        logging.error(f": {message}")
        print(f"{RED}{log_datetime}: {message} {RESET}")  # Print with red color
    elif log_level == 'success':
        logging.info(f": {message}")  
        print(f"{GREEN}{log_datetime}: {message} {RESET}")  # Print with green color
    else:
        logging.info(f": {message}")
        print(f"{log_datetime}: {message}")  # Print with no color
    
def clone_repository(repo_url, local_path, token):
    """Clone a repository to local path with authentication."""
    try:
        log_and_print(f"...Cloning repository {repo_url} to {local_path}...")
        
        # Construct authenticated URL for cloning
        url_parts = repo_url.split('://')
        if len(url_parts) == 2:
            protocol = url_parts[0]
            rest_of_url = url_parts[1]
            # Create authenticated URL with token
            authenticated_url = f"{protocol}://{token}@{rest_of_url}"
        else:
            authenticated_url = repo_url
            
        # Clone the repository
        result = subprocess.run(
            ['git', 'clone', authenticated_url, local_path], 
            check=True, 
            stderr=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True
        )
        log_and_print(f"...Repository cloned successfully")
        return True
    except subprocess.CalledProcessError as e:
        log_and_print(f"...Error cloning repository: {e.stderr}", "error")
        return False
    except Exception as e:
        log_and_print(f"...Unexpected error during cloning: {str(e)}", "error")
        return False

def get_default_branch(repo_path):
    """Get the default branch of a repository."""
    try:
        result = subprocess.run(
            ['git', 'symbolic-ref', '--short', 'HEAD'],
            cwd=repo_path,
            check=True,
            stdout=subprocess.PIPE,
            text=True
        )
        branch = result.stdout.strip()
        log_and_print(f"...Default branch is {branch}")
        return branch
    except subprocess.CalledProcessError as e:
        log_and_print(f"...Error getting default branch: {e}", "error")
        return "main"  # Default to main if we can't get the branch
    except Exception as e:
        log_and_print(f"...Unexpected error getting default branch: {str(e)}", "error")
        return "main"

def create_new_branch(repo_path, base_branch, new_branch):
    """Create a new branch from the specified base branch."""
    try:
        # Make sure we're on the base branch
        log_and_print(f"...Checking out base branch {base_branch}...")
        subprocess.run(
            ['git', 'checkout', base_branch], 
            cwd=repo_path, 
            check=True,
            stderr=subprocess.PIPE
        )
        
        # Pull latest changes
        log_and_print(f"...Pulling latest changes from origin/{base_branch}...")
        subprocess.run(
            ['git', 'pull', 'origin', base_branch], 
            cwd=repo_path, 
            check=True,
            stderr=subprocess.PIPE
        )
        
        # Create and checkout the new branch
        log_and_print(f"...Creating new branch {new_branch}...")
        subprocess.run(
            ['git', 'checkout', '-b', new_branch], 
            cwd=repo_path, 
            check=True,
            stderr=subprocess.PIPE
        )
        log_and_print(f"...Created and checked out new branch {new_branch}", "success")
        return True
    except subprocess.CalledProcessError as e:
        log_and_print(f"...Error creating branch: {e.stderr}", "error")
        return False
    except Exception as e:
        log_and_print(f"...Unexpected error creating branch: {str(e)}", "error")
        return False

def replace_text_in_files(repo_path, old_text, new_text, file_extensions=None):
    """Replace text in all files in the repository."""
    files_changed = 0
    files_with_matches = []
    
    log_and_print(f"...Replacing '{old_text}' with '{new_text}' in repository...")
    
    # Compile a regular expression for file extensions if provided
    extension_pattern = None
    if file_extensions:
        ext_list = file_extensions.split(',')
        ext_list = [ext.strip().lstrip('.') for ext in ext_list]
        extension_pattern = re.compile(r'\.(' + '|'.join(ext_list) + r')$')
    
    for root, _, files in os.walk(repo_path):
        if '.git' in root:
            continue
            
        for file in files:
            # Skip binary files or files that don't match our extensions
            file_path = os.path.join(root, file)
            
            # Skip files that don't match our extension pattern
            if extension_pattern and not extension_pattern.search(file):
                continue
                
            try:
                with open(file_path, 'r', errors='ignore') as f:
                    content = f.read()
                
                if old_text in content:
                    # Replace the text
                    new_content = content.replace(old_text, new_text)
                    with open(file_path, 'w') as f:
                        f.write(new_content)
                    
                    files_changed += 1
                    rel_path = os.path.relpath(file_path, repo_path)
                    files_with_matches.append(rel_path)
                    log_and_print(f"...Updated file: {rel_path}")
            except (UnicodeDecodeError, IsADirectoryError):
                # Skip binary files or any that can't be decoded
                continue
                
    if files_changed > 0:
        log_and_print(f"...Changed {files_changed} files", "success")
    else:
        log_and_print(f"...No files contained the text '{old_text}'", "info")
        
    return files_changed, files_with_matches

def commit_and_push_changes(repo_path, commit_message, branch_name, token, repo_url):
    """Commit changes and push to remote repository."""
    try:
        # Check if there are changes to commit
        status_result = subprocess.run(
            ['git', 'status', '--porcelain'], 
            cwd=repo_path, 
            check=True, 
            stdout=subprocess.PIPE,
            text=True
        )
        
        if not status_result.stdout.strip():
            log_and_print("...No changes to commit")
            return False
        
        # Add all changes
        log_and_print("...Adding changes...")
        subprocess.run(
            ['git', 'add', '--all'], 
            cwd=repo_path, 
            check=True,
            stderr=subprocess.PIPE
        )
        
        # Commit changes
        log_and_print(f"...Committing changes with message: {commit_message}")
        subprocess.run(
            ['git', 'commit', '-m', commit_message], 
            cwd=repo_path, 
            check=True,
            stderr=subprocess.PIPE
        )
        
        # Set up the remote with token authentication
        # Remove any existing origin remote
        subprocess.run(
            ['git', 'remote', 'rm', 'origin'], 
            cwd=repo_path, 
            check=False,  # Don't fail if origin doesn't exist
            stderr=subprocess.PIPE
        )
        
        # Add the new origin with authentication
        url_parts = repo_url.split('://')
        if len(url_parts) == 2:
            protocol = url_parts[0]
            rest_of_url = url_parts[1]
            # Create authenticated URL with token
            authenticated_url = f"{protocol}://{token}@{rest_of_url}"
        else:
            authenticated_url = repo_url
            
        subprocess.run(
            ['git', 'remote', 'add', 'origin', authenticated_url], 
            cwd=repo_path, 
            check=True,
            stderr=subprocess.PIPE
        )
        
        # Push changes
        log_and_print(f"...Pushing changes to remote branch {branch_name}...")
        subprocess.run(
            ['git', 'push', '--set-upstream', 'origin', branch_name], 
            cwd=repo_path, 
            check=True,
            stderr=subprocess.PIPE
        )
        
        log_and_print("...Changes committed and pushed successfully", "success")
        return True
    except subprocess.CalledProcessError as e:
        log_and_print(f"...Error during commit or push: {e.stderr}", "error")
        return False
    except Exception as e:
        log_and_print(f"...Unexpected error during commit or push: {str(e)}", "error")
        return False

def create_pull_request(gh_client, repo_full_name, base_branch, new_branch, pr_title, pr_body):
    """Create a pull request using GitHub API."""
    try:
        log_and_print(f"...Creating pull request for {repo_full_name}...")
        
        # Get the repository
        repo = gh_client.get_repo(repo_full_name)
        
        # Create the pull request
        pr = repo.create_pull(
            title=pr_title,
            body=pr_body,
            head=new_branch,
            base=base_branch
        )
        
        log_and_print(f"...Pull request created successfully: {pr.html_url}", "success")
        return pr.html_url
    except GithubException as e:
        log_and_print(f"...GitHub API error creating pull request: {e.data.get('message', str(e))}", "error")
        return None
    except Exception as e:
        log_and_print(f"...Unexpected error creating pull request: {str(e)}", "error")
        return None

def cleanup_local_directory(directory_path):
    """Clean up local cloned directory with retries and delay."""
    if os.path.exists(directory_path):
        log_and_print(f"...Cleaning up local repository directory: {directory_path}")
        retries = 3  # Number of retries
        delay = 5  # Delay in seconds between retries

        time.sleep(delay)  # Wait before starting cleanup

        for attempt in range(retries):
            try:
                for root, dirs, files in os.walk(directory_path, topdown=False):
                    for name in files:
                        file_path = os.path.join(root, name)
                        try:
                            os.chmod(file_path, stat.S_IWRITE)  # Make file writable
                            os.remove(file_path)
                        except Exception as e:
                            log_and_print(f"...Error while cleanup: removing file {name}: {e}", "error")

                    for name in dirs:
                        dir_path = os.path.join(root, name)
                        try:
                            os.rmdir(dir_path)
                        except Exception as e:
                            log_and_print(f"...Error while cleanup: removing directory {name}: {e}", "error")

                os.rmdir(directory_path)
                log_and_print(f"...Cleanup completed successfully")
                return  # Exit if cleanup is successful
            except Exception as e:
                log_and_print(f"...Error while cleanup (attempt {attempt + 1}/{retries}): {e}", "error")
                time.sleep(delay)  # Wait before retrying

        log_and_print(f"...Failed to clean up directory after {retries} attempts", "error")

def process_repository(repo_info, github_token, old_text, new_text, new_branch_prefix, 
                     commit_message, pr_title, pr_body, summary_file_path, repos_directory, 
                     file_extensions=None):
    """Process a single repository to replace text and create PR."""
    repo_url, specified_branch = repo_info
    
    # Extract repository full name (owner/repo) from URL
    repo_full_name = repo_url.split('/')[-2] + '/' + repo_url.split('/')[-1].replace('.git', '')
    
    print_operation_header(repo_full_name, phase="Starting text replacement")
    
    # Create local directory name
    repo_name = repo_url.split('/')[-1].replace('.git', '')
    local_repo_path = os.path.join(repos_directory, repo_name)
    
    # Status tracking
    replaced_count = 0
    status = "failed"
    error_message = None
    pr_url = None
    summary_written = False  # Flag to track if we've already written to summary
    
    try:
        # Step 1: Clone the repository
        if not clone_repository(repo_url, local_repo_path, github_token):
            error_message = "Failed to clone repository"
            write_operation_summary(summary_file_path, repo_full_name, "N/A", 0, None, status, error_message)
            summary_written = True
            return
            
        # Step 2: Determine the base branch
        base_branch = specified_branch
        if not base_branch:
            base_branch = get_default_branch(local_repo_path)
            
        # Step 3: Create a new branch
        new_branch = f"{new_branch_prefix}{base_branch}"
        if not create_new_branch(local_repo_path, base_branch, new_branch):
            error_message = f"Failed to create branch from {base_branch}"
            write_operation_summary(summary_file_path, repo_full_name, new_branch, 0, None, status, error_message)
            summary_written = True
            cleanup_local_directory(local_repo_path)
            return
            
        # Step 4: Replace text in files
        replaced_count, files_changed = replace_text_in_files(local_repo_path, old_text, new_text, file_extensions)
        
        if replaced_count == 0:
            status = "no changes"
            error_message = f"No occurrences of '{old_text}' found"
            write_operation_summary(summary_file_path, repo_full_name, new_branch, 0, None, status, error_message)
            summary_written = True
            cleanup_local_directory(local_repo_path)
            return
            
        # Step 5: Commit and push changes
        if not commit_and_push_changes(local_repo_path, commit_message, new_branch, github_token, repo_url):
            error_message = "Failed to commit and push changes"
            write_operation_summary(summary_file_path, repo_full_name, new_branch, replaced_count, None, status, error_message)
            summary_written = True
            cleanup_local_directory(local_repo_path)
            return
            
        # Step 6: Create a pull request
        # Initialize GitHub client
        gh = Github(auth=Auth.Token(github_token))
        
        # Generate PR body with list of changed files
        detailed_pr_body = f"{pr_body}\n\n### Files Changed:\n"
        for file in files_changed:
            detailed_pr_body += f"- {file}\n"
            
        pr_url = create_pull_request(
            gh, 
            repo_full_name, 
            base_branch, 
            new_branch, 
            pr_title, 
            detailed_pr_body
        )
        
        if pr_url:
            status = "success"
        else:
            status = "pr creation failed"
            error_message = "Failed to create pull request"
            
    except Exception as e:
        status = "error"
        error_message = str(e)
        log_and_print(f"...Error processing repository {repo_full_name}: {e}", "error")
    finally:
        # Clean up local directory
        cleanup_local_directory(local_repo_path)
        
        # Record the operation in summary file only if not already written
        if not summary_written:
            write_operation_summary(
                summary_file_path, 
                repo_full_name, 
                new_branch, 
                replaced_count, 
                pr_url, 
                status, 
                error_message
            )
        
        log_and_print(f"...Completed processing for {repo_full_name} with status: {status}")
        return status, pr_url

def main():
    parser = argparse.ArgumentParser(description="Replace text in GitHub repositories and create pull requests")
    parser.add_argument("--token", required=True, help="GitHub personal access token or environment variable name containing the token")
    parser.add_argument("--repos_file", required=True, help="Path to file containing list of repositories")
    parser.add_argument("--old_text", required=True, help="Text to be replaced")
    parser.add_argument("--new_text", required=True, help="New text that will replace the old text")
    parser.add_argument("--branch_prefix", default="text-replace-", help="Prefix for the new branch name")
    parser.add_argument("--commit_msg", default=None, help="Custom commit message")
    parser.add_argument("--pr_title", default=None, help="Custom PR title")
    parser.add_argument("--pr_body", default=None, help="Custom PR body")
    parser.add_argument("--output_dir", default="./output", help="Directory for output files")
    parser.add_argument("--file_extensions", default=None, help="Comma-separated list of file extensions to process (e.g., 'js,html,css')")
    parser.add_argument("--github_url", default=DEFAULT_GITHUB_BASE_URL, help=f"Base GitHub URL (default: {DEFAULT_GITHUB_BASE_URL})")
    parser.add_argument("--github_api_url", default=DEFAULT_GITHUB_API_URL, help=f"GitHub API URL (default: {DEFAULT_GITHUB_API_URL})")
    
    args = parser.parse_args()
    
    # Create output directory if it doesn't exist
    output_folder = args.output_dir
    if not os.path.exists(output_folder):
        os.makedirs(output_folder)


    # Extract base filename from repos file for naming logs
    base_filename = os.path.splitext(os.path.basename(args.repos_file))[0]
    
    # Generate output filenames based on current time
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')
    log_file_path = os.path.join(output_folder, f"TEXT_REPLACE_LOG_{base_filename}_{current_datetime}.log")
    summary_file_path = os.path.join(output_folder, f"TEXT_REPLACE_SUMMARY_{base_filename}_{current_datetime}.csv")
    
    # Ensure log directory exists
    log_directory = os.path.dirname(log_file_path)
    if not os.path.exists(log_directory):
        os.makedirs(log_directory)
    
    ### Set up the logger
    logging.basicConfig(filename=f"{log_file_path}",level=logging.INFO,format='%(asctime)s - %(levelname)s - %(message)s')

    # Create repos directory in output folder if it doesn't exist
    output_repos_directory = os.path.join(output_folder, "repos")
    if not os.path.exists(output_repos_directory):
        os.makedirs(output_repos_directory)
    log_and_print(f"...Using directory: {output_repos_directory} for cloned repositories", "info")

    # Update global URLs if specified in arguments
    global GITHUB_BASE_URL, GITHUB_API_URL
    
    # Use defaults if empty strings are provided
    GITHUB_BASE_URL = args.github_url if args.github_url else DEFAULT_GITHUB_BASE_URL
    GITHUB_API_URL = args.github_api_url if args.github_api_url else DEFAULT_GITHUB_API_URL
    
    # Check if token is an environment variable name and get its value if it is
    token = args.token
    if re.match(r'^[A-Za-z_][A-Za-z0-9_]*$', token) and token in os.environ:
        token = os.environ.get(token)
        log_and_print(f"...Using token from environment variable {args.token}")
    else:
        token = os.getenv(args.token)
        if not token:
            raise ValueError(f"...Environment variable '{args.token}' not set or empty")
    
    log_and_print(f"...Using GitHub URL: {GITHUB_BASE_URL}")
    log_and_print(f"...Using GitHub API URL: {GITHUB_API_URL}")

    
    # Set default branch prefix if not provided
    if args.branch_prefix is None:
        branch_prefix = "text-replace-"
    else:
        # Ensure branch prefix is stripped of whitespace and has a trailing hyphen
        branch_prefix = args.branch_prefix.strip()  
    # branch_prefix = args.branch_prefix.strip() or "text-replace-"

    # Set default messages if not provided
    commit_message = args.commit_msg or f"Replace '{args.old_text}' with '{args.new_text}'"
    pr_title = args.pr_title or f"Replace text: '{args.old_text}' → '{args.new_text}'"
    pr_body = args.pr_body or (
        f"This PR replaces all occurrences of `{args.old_text}` with `{args.new_text}`.\n\n"
        f"Automated PR created by text replacement utility."
    )
    
    # Load repositories from file
    repos = load_repositories_from_file(args.repos_file)
    if not repos:
        log_and_print("...No repositories found in the input file.", "error")
        return
    
    
    # Process each repository
    success_count = 0
    failure_count = 0
    no_change_count = 0
    
    for i, repo_info in enumerate(repos, 1):
        repo_url = repo_info[0]
        log_and_print(f"Processing repository {i}/{len(repos)}: {repo_url}")
        
        status, _ = process_repository(
            repo_info,
            token,  # Use the resolved token value
            args.old_text,
            args.new_text,
            branch_prefix,
            commit_message,
            pr_title,
            pr_body,
            summary_file_path,
            output_repos_directory,
            args.file_extensions
        )
        
        if status == "success":
            success_count += 1
        elif status == "no changes":
            no_change_count += 1
        else:
            failure_count += 1
    
    # Clean up local repo directory
    try:
        cleanup_local_directory(output_repos_directory)
    except Exception as e:
        log_and_print(f"Error cleaning up temporary directory: {e}", "error")
    
    # Print summary
    log_and_print("\n" + "="*80, "info")
    log_and_print("SUMMARY OF OPERATIONS", "info")
    log_and_print("="*80, "info")
    log_and_print(f"Total repositories processed: {len(repos)}", "info")
    log_and_print(f"Successful operations: {success_count}", "success" if success_count > 0 else "info")
    log_and_print(f"Repositories with no changes needed: {no_change_count}", "info")
    log_and_print(f"Failed operations: {failure_count}", "error" if failure_count > 0 else "info")
    log_and_print(f"Summary file: {summary_file_path}", "info")
    log_and_print(f"Log file: {log_file_path}", "info")
    log_and_print("="*80, "info")

if __name__ == "__main__":
    main()
