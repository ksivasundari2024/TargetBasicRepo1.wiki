
import os
import sys
import argparse
import datetime
import logging
import time
import csv
from github import Github, GithubException

# GitHub API base URLs
GH_SOURCE_BASE_API_URL = "https://api.github.com"
GH_TARGET_BASE_API_URL = "https://api.github.com"

# Global token variables
GH_SOURCE_TOKEN = None
GH_TARGET_TOKEN = None

# Global verification settings
GH_SOURCE_VERIFY = True
GH_TARGET_VERIFY = True

def log_and_print(message, log_level='info'):
    """Write to log file and print to console with appropriate formatting"""
    RED = '\033[31m'
    GREEN = '\033[32m'
    ORANGE = '\033[38;5;214m'
    BLUE = '\033[94m'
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
        print(f"{BLUE}{log_datetime}: INFO: {message}{RESET}")

def load_repositories_from_file(repo_file_path):
    """
    Load repository mappings from a file.
    
    Expected format:
    source_repo::target_repo
    
    Args:
        repo_file_path: Path to the repository mapping file
        
    Returns:
        List of tuples containing (source_repo, target_repo)
    """
    repo_mappings = []
    
    try:
        with open(repo_file_path, 'r') as file:
            for line in file:
                line = line.strip()
                if line and not line.startswith('#'):
                    try:
                        # Support both :: and comma as separators for better compatibility
                        if '::' in line:
                            source_repo, target_repo = line.split('::')
                        elif ',' in line:
                            source_repo, target_repo = line.split(',')
                        else:
                            log_and_print(f"Invalid repository mapping format: {line}", 'error')
                            continue
                        
                        repo_mappings.append((source_repo.strip(), target_repo.strip()))
                    except ValueError:
                        log_and_print(f"Invalid repository mapping format: {line}", 'error')
    except Exception as e:
        log_and_print(f"Error loading repository mappings: {str(e)}", 'error')
        sys.exit(1)
    
    return repo_mappings

def create_github_client(base_url, token, verify=True):
    """Create a GitHub client with certificate validation."""
    try:
        if verify is False:
            import urllib3
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
            return Github(base_url=base_url, login_or_token=token, verify=False)
        elif isinstance(verify, str):  # Certificate path provided
            return Github(base_url=base_url, login_or_token=token, verify=verify)
        else:  # Default verification
            return Github(base_url=base_url, login_or_token=token)
    except Exception as e:
        log_and_print(f"Error creating GitHub client: {str(e)}", 'error')
        return None

def setup_logging(output_dir, script_name):
    """Set up logging to file and console"""
    timestamp = datetime.datetime.now().strftime("%d%b%Y_%H%M")
    log_filename = f"{output_dir}/{script_name}_LOG_{timestamp}.log"
    
    # Create formatter
    formatter = logging.Formatter('%(asctime)s - %(levelname)s - : %(message)s')
    
    # Setup file handler
    file_handler = logging.FileHandler(log_filename)
    file_handler.setFormatter(formatter)
    
    # Setup stream handler for console output
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    
    # Setup logger
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)
    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)
    
    return log_filename, timestamp

def migrate_labels(source_repo, target_repo, options):
    """Migrate all labels from source to target repository"""
    labels_migrated = 0
    labels_updated = 0
    error_count = 0
    
    try:
        # Get all source labels
        source_labels = list(source_repo.get_labels())
        log_and_print(f"Found {len(source_labels)} labels in source repository", 'info')
        
        # Get all target labels for faster lookup
        target_labels = list(target_repo.get_labels())
        target_label_dict = {label.name: label for label in target_labels}
        
        # Process each label
        for label in source_labels:
            try:
                # Check if label exists in target
                if label.name in target_label_dict:
                    target_label = target_label_dict[label.name]
                    log_and_print(f"Label '{label.name}' already exists in target repo", 'info')
                    
                    # Check if label properties differ
                    if (target_label.color != label.color or 
                        (hasattr(target_label, 'description') and 
                         hasattr(label, 'description') and
                         target_label.description != label.description)):
                        
                        target_label.edit(
                            name=label.name,
                            color=label.color,
                            description=label.description if hasattr(label, 'description') else ""
                        )
                        log_and_print(f"Updated label '{label.name}' in target repository", 'success')
                        labels_updated += 1
                else:
                    # Create new label
                    log_and_print(f"Creating label '{label.name}' in target repo", 'info')
                    label_color = label.color if hasattr(label, 'color') else "ededed"  # default light gray
                    label_description = label.description if hasattr(label, 'description') else ""
                    
                    target_repo.create_label(
                        name=label.name,
                        color=label_color,
                        description=label_description
                    )
                    log_and_print(f"Created label '{label.name}' in target repository", 'success')
                    labels_migrated += 1
                
                # Prevent rate limiting
                time.sleep(0.5)
            
            except Exception as e:
                log_and_print(f"Error migrating label '{label.name}': {str(e)}", 'error')
                error_count += 1
    
    except Exception as e:
        log_and_print(f"Error retrieving labels: {str(e)}", 'error')
        error_count += 1
    
    return (labels_migrated, labels_updated, error_count)

def migrate_milestones(source_repo, target_repo, options):
    """Migrate all milestones from source to target repository"""
    milestones_migrated = 0
    milestones_updated = 0
    error_count = 0
    
    try:
        # Get all source milestones
        source_milestones = list(source_repo.get_milestones(state='all'))
        log_and_print(f"Found {len(source_milestones)} milestones in source repository", 'info')
        
        # Get all target milestones for faster lookup
        target_milestones = list(target_repo.get_milestones(state='all'))
        target_milestone_dict = {milestone.title: milestone for milestone in target_milestones}
        
        # Process each milestone
        for milestone in source_milestones:
            try:
                # Check if milestone exists in target
                if milestone.title in target_milestone_dict:
                    target_milestone = target_milestone_dict[milestone.title]
                    log_and_print(f"Milestone '{milestone.title}' already exists in target repo", 'info')
                    
                    # Check if milestone properties differ
                    needs_update = False
                    update_params = {"title": milestone.title}
                    
                    # Check state difference
                    if target_milestone.state != milestone.state:
                        needs_update = True
                        update_params["state"] = milestone.state
                    
                    # Check description difference
                    if (hasattr(target_milestone, 'description') and 
                        hasattr(milestone, 'description') and
                        target_milestone.description != milestone.description):
                        needs_update = True
                        update_params["description"] = milestone.description or ""
                    
                    # Check due date difference - only update if source has a value
                    if milestone.due_on and target_milestone.due_on != milestone.due_on:
                        needs_update = True
                        update_params["due_on"] = milestone.due_on
                    
                    # Apply updates if needed
                    if needs_update:
                        try:
                            log_and_print(f"Updating milestone '{milestone.title}' in target repository", 'info')
                            target_milestone.edit(**update_params)
                            log_and_print(f"Updated milestone '{milestone.title}' in target repository", 'success')
                            milestones_updated += 1
                        except Exception as update_error:
                            log_and_print(f"Error updating milestone '{milestone.title}': {update_error.__class__.__name__}: {str(update_error)}", 'error')
                            error_count += 1
                else:
                    # Create new milestone
                    log_and_print(f"Creating milestone '{milestone.title}' in target repo", 'info')
                    
                    try:
                        # Debug milestone attributes
                        log_and_print(f"Milestone '{milestone.title}' details - State: {milestone.state}, Due date: {milestone.due_on}", 'info')
                        
                        # Create milestone with minimal required parameters first
                        new_milestone = target_repo.create_milestone(
                            title=milestone.title,
                            description=milestone.description or ""
                        )
                        
                        # Set additional parameters if available
                        if milestone.state == "closed":
                            new_milestone.edit(title=milestone.title, state="closed")
                            
                        # Due date handling requires special care
                        if milestone.due_on:
                            try:
                                new_milestone.edit(title=milestone.title, due_on=milestone.due_on)
                            except Exception as due_date_error:
                                log_and_print(f"Warning: Could not set due date for milestone '{milestone.title}': {str(due_date_error)}", 'warning')
                        
                        log_and_print(f"Created milestone '{milestone.title}' in target repository", 'success')
                        milestones_migrated += 1
                    except AssertionError as ae:
                        log_and_print(f"Assertion error creating milestone '{milestone.title}': {str(ae)}", 'error')
                        error_count += 1
                    except GithubException as ge:
                        error_message = ge.data.get('message', str(ge)) if hasattr(ge, 'data') and isinstance(ge.data, dict) else str(ge)
                        log_and_print(f"GitHub API error creating milestone '{milestone.title}': {error_message}", 'error')
                        error_count += 1
                
                # Prevent rate limiting
                time.sleep(0.5)
            
            except GithubException as ge:
                error_message = ge.data.get('message', str(ge)) if hasattr(ge, 'data') and isinstance(ge.data, dict) else str(ge)
                log_and_print(f"GitHub API error migrating milestone '{milestone.title}': {error_message}", 'error')
                error_count += 1
            except Exception as e:
                log_and_print(f"Error migrating milestone '{milestone.title}': {e.__class__.__name__}: {str(e)}", 'error')
                error_count += 1
    
    except Exception as e:
        log_and_print(f"Error retrieving milestones: {str(e)}", 'error')
        error_count += 1
    
    return (milestones_migrated, milestones_updated, error_count)

def migrate_labels_and_milestones(source_repo_path, target_repo_path, source_client, target_client, options):
    """Migrate labels and milestones from source to target repository"""
    results = {
        'source_repo': source_repo_path,
        'target_repo': target_repo_path,
        'labels_migrated': 0,
        'labels_updated': 0,
        'milestones_migrated': 0,
        'milestones_updated': 0,
        'errors': 0
    }
    
    try:
        # Get repository objects
        source_org, source_repo_name = source_repo_path.split('/')
        target_org, target_repo_name = target_repo_path.split('/')
        
        try:
            source_repo = source_client.get_repo(source_repo_path)
        except Exception as e:
            log_and_print(f"Error accessing source repository {source_repo_path}: {str(e)}", 'error')
            results['errors'] += 1
            return results
        
        try:
            target_repo = target_client.get_repo(target_repo_path)
        except Exception as e:
            log_and_print(f"Error accessing target repository {target_repo_path}: {str(e)}", 'error')
            results['errors'] += 1
            return results
        
        log_and_print(f"Beginning label and milestone migration for {source_repo_path} -> {target_repo_path}", 'info')
        
        # Migrate labels
        labels_migrated, labels_updated, label_errors = migrate_labels(source_repo, target_repo, options)
        results['labels_migrated'] = labels_migrated
        results['labels_updated'] = labels_updated
        results['errors'] += label_errors
        
        # Migrate milestones
        milestones_migrated, milestones_updated, milestone_errors = migrate_milestones(source_repo, target_repo, options)
        results['milestones_migrated'] = milestones_migrated
        results['milestones_updated'] = milestones_updated
        results['errors'] += milestone_errors
        
        # Log summary for this repository
        log_and_print(f"Label and milestone migration summary for {source_repo_path} -> {target_repo_path}:", 'info')
        log_and_print(f"  Labels: {labels_migrated} migrated, {labels_updated} updated", 'success')
        log_and_print(f"  Milestones: {milestones_migrated} migrated, {milestones_updated} updated", 'success')
        
        if results['errors'] > 0:
            log_and_print(f"  Errors encountered: {results['errors']}", 'error')
        
        log_and_print(f"Completed label and milestone migration for {source_repo_path} -> {target_repo_path}", 'success')
    
    except Exception as e:
        log_and_print(f"Error during migration: {str(e)}", 'error')
        results['errors'] += 1
    
    return results

def write_results_to_csv(results, output_file):
    """Write migration results to a CSV file"""
    fieldnames = [
        'source_repo', 'target_repo', 
        'labels_migrated', 'labels_updated',
        'milestones_migrated', 'milestones_updated',
        'errors'
    ]
    
    try:
        with open(output_file, 'w', newline='') as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()
            
            for result in results:
                writer.writerow(result)
        
        log_and_print(f"Migration summary saved to {output_file}", 'success')
    except Exception as e:
        log_and_print(f"Error writing results to CSV: {str(e)}", 'error')

def main():
    """Main function to handle label and milestone migration."""
    global GH_SOURCE_BASE_API_URL, GH_TARGET_BASE_API_URL
    global GH_SOURCE_TOKEN, GH_TARGET_TOKEN
    global GH_SOURCE_VERIFY, GH_TARGET_VERIFY
    
    parser = argparse.ArgumentParser(description="Migrate GitHub labels and milestones between repositories")
    parser.add_argument('-r', '--input_file', type=str, required=True, 
                        help="Input file containing repository mappings (format: source_repo::target_repo)")
    parser.add_argument('-st', '--source_token_env', type=str, required=True, 
                        help="Environment variable name for Source GitHub token")
    parser.add_argument('-dt', '--target_token_env', type=str, required=True, 
                        help="Environment variable name for Target GitHub token")
    parser.add_argument('-sc', '--source_cert_path', type=str, 
                        help="Path to Source GitHub certificate")
    parser.add_argument('-tc', '--target_cert_path', type=str, 
                        help="Path to Target GitHub certificate")
    parser.add_argument('-o', '--output_folder', type=str, default='./output', 
                        help="Output folder for logs")
    parser.add_argument('-su', '--source_url', type=str, default=GH_SOURCE_BASE_API_URL, 
                        help="Source GitHub API URL")
    parser.add_argument('-tu', '--target_url', type=str, default=GH_TARGET_BASE_API_URL, 
                        help="Target GitHub API URL")
    
    args = parser.parse_args()
    
    # Create output directory if it doesn't exist
    os.makedirs(args.output_folder, exist_ok=True)
    
    # Setup logging
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')
    logging.basicConfig(
        filename=f"{args.output_folder}/LABEL_MILESTONE_MIGRATION_LOG_{current_datetime}.log",
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )
    
    # Update global API URLs
    GH_SOURCE_BASE_API_URL = args.source_url
    GH_TARGET_BASE_API_URL = args.target_url
    
    # Setup SSL verification
    if args.source_cert_path:
        GH_SOURCE_VERIFY = args.source_cert_path
        log_and_print(f"Using custom certificate for source GitHub: {args.source_cert_path}", 'info')
    
    if args.target_cert_path:
        GH_TARGET_VERIFY = args.target_cert_path
        log_and_print(f"Using custom certificate for target GitHub: {args.target_cert_path}", 'info')
    
    # Get tokens from environment variables
    GH_SOURCE_TOKEN = os.environ.get(args.source_token_env)
    if not GH_SOURCE_TOKEN:
        log_and_print(f"Error: {args.source_token_env} environment variable not set", 'error')
        sys.exit(1)
    
    GH_TARGET_TOKEN = os.environ.get(args.target_token_env)
    if not GH_TARGET_TOKEN:
        log_and_print(f"Error: {args.target_token_env} environment variable not set", 'error')
        sys.exit(1)
    
    # Summary CSV file
    output_file = f"{args.output_folder}/LABEL_MILESTONE_STATUS_{current_datetime}.csv"
    
    # Load repository mappings
    repo_mappings = load_repositories_from_file(args.input_file)
    log_and_print(f"Successfully loaded {len(repo_mappings)} repository mappings", 'info')
    
    # Start migration
    log_and_print("=== Starting Label and Milestone Migration (GHES to GHEC) ===", 'info')
    
    # Create GitHub clients
    source_client = create_github_client(GH_SOURCE_BASE_API_URL, GH_SOURCE_TOKEN, GH_SOURCE_VERIFY)
    if not source_client:
        log_and_print("Failed to create source GitHub client", 'error')
        sys.exit(1)
    
    target_client = create_github_client(GH_TARGET_BASE_API_URL, GH_TARGET_TOKEN, GH_TARGET_VERIFY)
    if not target_client:
        log_and_print("Failed to create target GitHub client", 'error')
        sys.exit(1)
    
    # Test connections
    try:
        source_user = source_client.get_user().login
        log_and_print(f"Successfully connected to source GitHub as {source_user}", 'success')
    except Exception as e:
        log_and_print(f"Error connecting to source GitHub: {str(e)}", 'error')
        sys.exit(1)
    
    try:
        target_user = target_client.get_user().login
        log_and_print(f"Successfully connected to target GitHub as {target_user}", 'success')
    except Exception as e:
        log_and_print(f"Error connecting to target GitHub: {str(e)}", 'error')
        sys.exit(1)
    
    # Options for migration - since command line options were removed, 
    # we'll set defaults that always migrate and update everything
    options = {}
    
    # Process each repository mapping
    all_results = []
    
    for source_repo_path, target_repo_path in repo_mappings:
        result = migrate_labels_and_milestones(
            source_repo_path, target_repo_path, 
            source_client, target_client, 
            options
        )
        all_results.append(result)
    
    # Write results to CSV
    write_results_to_csv(all_results, output_file)
    
    # Log migration statistics
    total_labels_migrated = sum(r['labels_migrated'] for r in all_results)
    total_labels_updated = sum(r['labels_updated'] for r in all_results)
    total_milestones_migrated = sum(r['milestones_migrated'] for r in all_results)
    total_milestones_updated = sum(r['milestones_updated'] for r in all_results)
    total_errors = sum(r['errors'] for r in all_results)
    
    log_and_print("=== Label and Milestone Migration Summary ===", 'info')
    log_and_print(f"Total repositories processed: {len(repo_mappings)}", 'info')
    log_and_print(f"Total labels migrated: {total_labels_migrated}", 'success')
    log_and_print(f"Total labels updated: {total_labels_updated}", 'success')
    log_and_print(f"Total milestones migrated: {total_milestones_migrated}", 'success')
    log_and_print(f"Total milestones updated: {total_milestones_updated}", 'success')
    
    if total_errors > 0:
        log_and_print(f"Total errors: {total_errors}", 'error')
    else:
        log_and_print("Total errors: 0", 'info')
    
    log_and_print("=== Label and Milestone Migration Completed ===", 'success')

if __name__ == "__main__":
    main()
