"""
GitHub Repository Environment Migration Utility

This script migrates GitHub repository environments, including:
- Environment variables
- Environment secrets
- Deployment protection rules (wait timer, required reviewers, branch policies)

Usage:
    python gh_util_environment.py -i <input_file> -st <source_token_env> -dt <target_token_env> [-sc <source_cert>] [-tc <target_cert>] [-o <output_dir>]
"""

import os
import sys
import json
import logging
import argparse
from datetime import datetime
import requests
import urllib3
from github import Github
from github.GithubException import GithubException
import base64

# Suppress SSL warnings
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Constants for GitHub URLs and SSL verification
SOURCE_GITHUB_URL = "https://api.github.com"
TARGET_GITHUB_URL = "https://api.github.com"
SOURCE_VERIFY_SSL = None  # Will be set in main()
TARGET_VERIFY_SSL = None  # Will be set in main()

def setup_logging(output_folder):
    """Setup logging configuration"""
    os.makedirs(output_folder, exist_ok=True)
    timestamp = datetime.now().strftime('%d%b%Y_%H%M%S')
    log_file = os.path.join(output_folder, f'environment_migration_{timestamp}.log')
    
    # Remove any existing handlers
    for handler in logging.root.handlers[:]:
        logging.root.removeHandler(handler)
    
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s: %(levelname)s: %(message)s',
        handlers=[
            logging.FileHandler(log_file)
        ],
        datefmt='%d%b%Y_%H%M%S'
    )

def log_and_print(message, log_level='info'):
    """Write to log file and print to console with appropriate formatting"""
    RED = '\033[31m'
    GREEN = '\033[32m'
    ORANGE = '\033[38;5;214m'
    RESET = '\033[0m'
    
    log_datetime = datetime.now().strftime('%d%b%Y_%H%M%S')
    
    # Clear any previous line and print the new message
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
    
    # Ensure cursor is at the start of a new line
    sys.stdout.flush()

def get_environments(repo, token):
    """Get all environments from a repository"""
    try:
        url = f"{SOURCE_GITHUB_URL}/repos/{repo}/environments"
        headers = {
            "Accept": "application/vnd.github.v3+json",
            "Authorization": f"token {token}"
        }
        response = requests.get(url, headers=headers, verify=SOURCE_VERIFY_SSL)
        
        if response.status_code == 404:
            log_and_print(f"Repository {repo} not found or no access with provided token", 'warning')
            return {}
        elif response.status_code == 401:
            log_and_print(f"Authentication failed. Please check if token has correct permissions", 'error')
            return None
        elif response.status_code == 403:
            log_and_print(f"Token lacks permission to access environments for {repo}", 'error')
            return None
            
        response.raise_for_status()
        
        # Log raw response for debugging
        log_and_print(f"Environments response received for {repo}", 'info')
        
        # Convert response to dictionary with environment name as key
        environments = {}
        for env in response.json().get('environments', []):
            # Initialize environment settings
            wait_timer = 0
            prevent_self_review = False
            reviewers = []
            
            # Process protection rules array if it exists
            if 'protection_rules' in env and env['protection_rules']:
                for rule in env['protection_rules']:
                    # Extract wait timer
                    if rule.get('type') == 'wait_timer':
                        wait_timer = rule.get('wait_timer', 0)
                        log_and_print(f"Found wait timer: {wait_timer} minutes for environment {env['name']}", 'info')
                    
                    # Extract reviewers and prevent_self_review setting
                    if rule.get('type') == 'required_reviewers':
                        prevent_self_review = rule.get('prevent_self_review', False)
                        
                        # Process reviewers
                        if 'reviewers' in rule and rule['reviewers']:
                            for reviewer_obj in rule['reviewers']:
                                reviewer_type = reviewer_obj.get('type')
                                reviewer_data = reviewer_obj.get('reviewer', {})
                                
                                if reviewer_type and reviewer_data and 'id' in reviewer_data:
                                    reviewers.append({
                                        'type': reviewer_type,
                                        'id': reviewer_data['id']
                                    })
                            
                            log_and_print(f"Found {len(reviewers)} required reviewers for environment {env['name']}", 'info')
            
            # Extract deployment branch policy
            branch_policy = None
            if 'deployment_branch_policy' in env and env['deployment_branch_policy']:
                branch_policy = {
                    'protected_branches': env['deployment_branch_policy'].get('protected_branches', False),
                    'custom_branch_policies': env['deployment_branch_policy'].get('custom_branch_policies', False)
                }
                log_and_print(f"Found branch policy for environment {env['name']}", 'info')
            
            # Store environment data
            environments[env['name']] = {
                'wait_timer': wait_timer,
                'prevent_self_review': prevent_self_review,
                'reviewers': reviewers,
                'deployment_branch_policy': branch_policy,
                'can_admins_bypass': env.get('can_admins_bypass', True)
            }
            
            log_and_print(f"Retrieved environment: {env['name']} with wait_timer: {wait_timer}, reviewers: {len(reviewers)}", 'info')
        
        if not environments:
            log_and_print(f"No environments configured in repository {repo}", 'warning')
        
        return environments
    except requests.exceptions.RequestException as e:
        log_and_print(f"Network error accessing environments for {repo}: {str(e)}", 'error')
        return None

def get_environment_variables(repo, env_name, token):
    """Get environment variables using REST API"""
    try:
        url = f"{SOURCE_GITHUB_URL}/repos/{repo}/environments/{env_name}/variables"
        headers = {
            "Accept": "application/vnd.github.v3+json",
            "Authorization": f"token {token}"
        }
        response = requests.get(url, headers=headers, verify=SOURCE_VERIFY_SSL)
        response.raise_for_status()
        return response.json().get('variables', [])
    except Exception as e:
        log_and_print(f"Error fetching environment variables: {str(e)}", 'error')
        return []

def get_environment_secrets(repo, env_name, token):
    """Get environment secrets using REST API"""
    try:
        url = f"{SOURCE_GITHUB_URL}/repos/{repo}/environments/{env_name}/secrets"
        headers = {
            "Accept": "application/vnd.github.v3+json",
            "Authorization": f"token {token}"
        }
        response = requests.get(url, headers=headers, verify=SOURCE_VERIFY_SSL)
        response.raise_for_status()
        return response.json().get('secrets', [])
    except Exception as e:
        log_and_print(f"Error fetching environment secrets: {str(e)}", 'error')
        return []

def create_environment(repo, env_name, env_config, token):
    """Create or update an environment using REST API"""
    try:
        url = f"{TARGET_GITHUB_URL}/repos/{repo}/environments/{env_name}"
        headers = {
            "Accept": "application/vnd.github.v3+json",
            "Authorization": f"token {token}"
        }
        
        # Log what we're sending to the API
        log_and_print(f"Creating environment {env_name} with config: wait_timer={env_config.get('wait_timer', 0)}, reviewers={len(env_config.get('reviewers', []))}", 'info')
        
        # Create a proper payload for the API
        payload = {
            'can_admins_bypass': env_config.get('can_admins_bypass', True)
        }
        
        # Wait timer
        if 'wait_timer' in env_config and env_config['wait_timer'] > 0:
            payload['wait_timer'] = env_config['wait_timer']
            log_and_print(f"Setting wait timer to {env_config['wait_timer']} minutes for {env_name}", 'info')
            
        # Reviewers and prevent_self_review
        has_reviewers = 'reviewers' in env_config and env_config['reviewers']
        if has_reviewers:
            payload['reviewers'] = env_config['reviewers']
            log_and_print(f"Setting {len(env_config['reviewers'])} reviewers for {env_name}", 'info')
            
            # Only set prevent_self_review if we have reviewers
            if 'prevent_self_review' in env_config and env_config['prevent_self_review']:
                payload['prevent_self_review'] = env_config['prevent_self_review']
                log_and_print(f"Enabling prevent_self_review for {env_name}", 'info')
        else:
            # If no reviewers, don't set prevent_self_review regardless
            log_and_print(f"Skipping prevent_self_review for {env_name} because no reviewers are present", 'warning')
            
        # Deployment branch policy
        if 'deployment_branch_policy' in env_config and env_config['deployment_branch_policy']:
            payload['deployment_branch_policy'] = env_config['deployment_branch_policy']
            log_and_print(f"Setting branch deployment policy for {env_name}", 'info')
        
        response = requests.put(url, headers=headers, json=payload, verify=TARGET_VERIFY_SSL)
        
        # Log the request and response for debugging
        log_and_print(f"API Request URL: {url}", 'info')
        log_and_print(f"API Request Payload: {json.dumps(payload)}", 'info')
        
        # Log response status and any error message
        if response.status_code >= 400:
            log_and_print(f"Error response from API: {response.status_code} - {response.text}", 'error')
        else:
            log_and_print(f"API Response: {response.status_code} - {response.text[:100]}...", 'info')
        
        response.raise_for_status()
        log_and_print(f"Successfully created/updated environment {env_name}", 'success')
        return True
    except Exception as e:
        log_and_print(f"Error creating environment {env_name}: {str(e)}", 'error')
        return False

def create_environment_variable(repo, env_name, var_name, var_value, token):
    """Create an environment variable using REST API"""
    try:
        url = f"{TARGET_GITHUB_URL}/repos/{repo}/environments/{env_name}/variables"
        headers = {
            "Accept": "application/vnd.github.v3+json",
            "Authorization": f"token {token}"
        }
        data = {
            "name": var_name,
            "value": var_value
        }
        response = requests.post(url, headers=headers, json=data, verify=TARGET_VERIFY_SSL)
        if response.status_code == 409:  # Variable already exists, try to update it
            update_url = f"{url}/{var_name}"
            response = requests.patch(update_url, headers=headers, json=data, verify=TARGET_VERIFY_SSL)
            response.raise_for_status()
            log_and_print(f"Updated environment variable '{var_name}'")
        else:
            response.raise_for_status()
            log_and_print(f"Created environment variable '{var_name}'")
        return True
    except Exception as e:
        log_and_print(f"Error creating/updating environment variable {var_name}: {str(e)}", 'error')
        return False

def create_environment_secret(repo, env_name, secret_name, token):
    """Create an environment secret using REST API"""
    try:
        # First get the public key
        key_url = f"{TARGET_GITHUB_URL}/repos/{repo}/environments/{env_name}/secrets/public-key"
        headers = {
            "Accept": "application/vnd.github.v3+json",
            "Authorization": f"token {token}"
        }
        key_response = requests.get(key_url, headers=headers, verify=TARGET_VERIFY_SSL)
        key_response.raise_for_status()
        key_data = key_response.json()
        
        # Create a placeholder value for the secret
        # Note: Actual secret values must be updated manually via GitHub UI
        placeholder = f"PLACEHOLDER_VALUE_FOR_{secret_name}"
        encoded_value = base64.b64encode(placeholder.encode()).decode()
        
        # Create secret with placeholder
        secret_url = f"{TARGET_GITHUB_URL}/repos/{repo}/environments/{env_name}/secrets/{secret_name}"
        data = {
            "encrypted_value": encoded_value,
            "key_id": key_data['key_id']
        }
        
        response = requests.put(secret_url, headers=headers, json=data, verify=TARGET_VERIFY_SSL)
        response.raise_for_status()
        return True
    except Exception as e:
        log_and_print(f"Error creating environment secret {secret_name}: {str(e)}", 'error')
        return False

def migrate_environment(source_repo, target_repo, env_name, env_data, source_token, target_token):
    """Migrate a single environment with its variables, secrets, and protection rules"""
    
    # Create environment with protection rules
    protection_rules = {
        "wait_timer": env_data.get('wait_timer', 0),
        "prevent_self_review": env_data.get('prevent_self_review', False),
        "reviewers": env_data.get('reviewers', []),
        "deployment_branch_policy": env_data.get('deployment_branch_policy', None)
    }
    
    if not create_environment(target_repo, env_name, protection_rules, target_token):
        log_and_print(f"Failed to create environment {env_name} in target repository", 'error')
        return False
    
    # Migrate environment variables
    variables = get_environment_variables(source_repo, env_name, source_token)
    var_count = 0
    for var in variables:
        if create_environment_variable(target_repo, env_name, var['name'], var['value'], target_token):
            var_count += 1
            log_and_print(f"Migrated environment variable: {var['name']}")
    
    if var_count > 0:
        log_and_print(f"Successfully migrated {var_count} environment variable(s)")
    
    # Migrate environment secrets
    secrets = get_environment_secrets(source_repo, env_name, source_token)
    secret_count = 0
    for secret in secrets:
        if create_environment_secret(target_repo, env_name, secret['name'], target_token):
            secret_count += 1
            log_and_print(f"Created environment secret placeholder: {secret['name']}", 'warning')
            log_and_print(f"Action Required: Update actual value via GitHub Settings > Environments > {env_name} > Secrets", 'warning')
    
    if secret_count > 0:
        log_and_print(f"Successfully migrated {secret_count} environment secret(s)")
    
    return True

def migrate_environments(source_repo, target_repo, source_token, target_token):
    """Migrate all environments from source to target repository"""
    try:
        # Get all environments from source repository
        environments = get_environments(source_repo, source_token)
        
        if not environments:
            log_and_print(f"No environments found in repository {source_repo}", 'warning')
            return True
        
        log_and_print(f"Found {len(environments)} environments in source repository {source_repo}")
        
        # Migrate each environment
        for env_name, env_data in environments.items():
            log_and_print(f"Migrating environment: {env_name}")
            if not migrate_environment(source_repo, target_repo, env_name, env_data, source_token, target_token):
                log_and_print(f"Error migrating environment {env_name}", 'error')
                return False
        
        return True
    except Exception as e:
        log_and_print(f"Error during environment migration: {str(e)}", 'error')
        return False

def load_repository_mappings(input_file):
    """Load repository mappings from input file"""
    if not os.path.exists(input_file):
        log_and_print(f"Input file not found: {input_file}", 'error')
        return None
        
    mappings = []
    try:
        with open(input_file, 'r') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):
                    source_repo, target_repo = line.split('::')
                    mappings.append((source_repo.strip(), target_repo.strip()))
        
        log_and_print(f"Successfully loaded {len(mappings)} repository mappings:")
        # for source, target in mappings:
        #     log_and_print(f"  {source} -> {target}")
        return mappings
        
    except Exception as e:
        log_and_print(f"Error loading repository mappings: {str(e)}", 'error')
        return None

def main():
    """Main function"""
    parser = argparse.ArgumentParser(description='GitHub Environment Migration Utility')
    parser.add_argument('-i', '--input_file', required=True, help='Input file containing repository mappings')
    parser.add_argument('-st', '--source_token_env', required=True, help='Source GitHub token environment variable')
    parser.add_argument('-dt', '--target_token_env', required=True, help='Target GitHub token environment variable')
    parser.add_argument('-sc', '--source_cert_path', help='Source GitHub certificate path')
    parser.add_argument('-tc', '--target_cert_path', help='Target GitHub certificate path')
    parser.add_argument('-o', '--output_folder', default='./output', help='Output folder for logs')
    
    args = parser.parse_args()
    
    # Setup logging
    setup_logging(args.output_folder)
    
    # Get tokens from environment variables
    source_token = os.getenv(args.source_token_env)
    target_token = os.getenv(args.target_token_env)
    
    if not source_token or not target_token:
        log_and_print("Source or target token not found in environment variables", 'error')
        return
    
    # Set SSL verification based on certificate paths
    global SOURCE_VERIFY_SSL, TARGET_VERIFY_SSL
    SOURCE_VERIFY_SSL = args.source_cert_path if args.source_cert_path else False
    TARGET_VERIFY_SSL = args.target_cert_path if args.target_cert_path else False
    
    log_and_print("=== Starting Environment Migration ===")
    log_and_print("")
    
    # Load repository mappings
    mappings = load_repository_mappings(args.input_file)
    if not mappings:
        log_and_print("No repository mappings found", 'error')
        return
    
    log_and_print(f"Successfully loaded {len(mappings)} repository mappings:")
    
    # Process each repository pair
    for source_repo, target_repo in mappings:
        log_and_print(f"Processing repository pair: >>> Source: {source_repo} --- Target: {target_repo}")
        
        # Migrate environments
        if migrate_environments(source_repo, target_repo, source_token, target_token):
            log_and_print(f"Completed all migrations for {source_repo} -> {target_repo}", 'success')
        else:
            log_and_print(f"Failed to complete all migrations for {source_repo} -> {target_repo}", 'error')
    
    log_and_print("=== Environment Migration Completed Successfully ===", 'success')

if __name__ == "__main__":
    main()
