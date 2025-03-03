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
import time

# Suppress SSL warnings
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Constants for GitHub URLs and SSL verification
SOURCE_GITHUB_URL = "https://api.github.com"
TARGET_GITHUB_URL = "https://api.github.com"
SOURCE_VERIFY_SSL = None  # Will be set in main()
TARGET_VERIFY_SSL = None  # Will be set in main()

# Add utility function for formatting at the module level for reuse 
def format_json_for_log(data):
    """Format JSON data to a simplified string representation for logging"""
    if not data:
        return "{}"
    
    # For simple data, just return the string
    if len(json.dumps(data)) < 40:
        return json.dumps(data)
    
    # For complex data structures, create a summary
    if isinstance(data, dict):
        summary = []
        for key, value in data.items():
            if isinstance(value, list) and len(value) > 0:
                summary.append(f"{key}=[{len(value)} items]")
            elif isinstance(value, dict) and value:
                summary.append(f"{key}={{...}}")
            else:
                summary.append(f"{key}={value}")
        
        return "{" + ", ".join(summary) + "}"
    elif isinstance(data, list):
        return f"[{len(data)} items]"
    else:
        return str(data)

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
    
    # Truncate long messages for console display
    console_message = message
    if len(console_message) > 80:  
        console_message = console_message[:77] + "..."
    
    # Format the message with level and timestamp
    if log_level.lower() == 'error':
        logging.error(f"{message}")
        formatted_message = f"{RED}{log_datetime}: ERROR: {console_message}{RESET}"
    elif log_level.lower() == 'success':
        logging.info(f"{message}")
        formatted_message = f"{GREEN}{log_datetime}: SUCCESS: {console_message}{RESET}"
    elif log_level.lower() == 'warning':
        logging.warning(f"{message}")
        formatted_message = f"{ORANGE}{log_datetime}: WARNING: {console_message}{RESET}"
    else:
        logging.info(f"{message}")
        formatted_message = f"{log_datetime}: INFO: {console_message}"
    
    # Print the message and ensure we end with a newline
    print(formatted_message, end='\n')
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
        log_and_print(f"Raw API response: {response.text[:500]}...", 'info')
        
        # Convert response to dictionary with environment name as key
        environments = {}
        for env in response.json().get('environments', []):
            # Initialize environment settings
            wait_timer = 0
            prevent_self_review = False
            reviewers = []
            app_risk_view_enabled = False
            
            # Process protection rules array if it exists
            if 'protection_rules' in env and env['protection_rules']:
                for rule in env['protection_rules']:
                    # Extract wait timer
                    if rule.get('type') == 'wait_timer':
                        wait_timer = rule.get('wait_timer', 0)
                        log_and_print(f"Found wait timer: {wait_timer} minutes for environment {env['name']}", 'info')
                    
                    log_and_print(f"=== rule : {rule}", 'info')
                    # Extract reviewers and prevent_self_review setting
                    if rule.get('type') == 'required_reviewers':
                        prevent_self_review = rule.get('prevent_self_review', False)
                        log_and_print(f"Found prevent_self_review: {prevent_self_review} for environment {env['name']}", 'info')
                        # Process reviewers
                        if 'reviewers' in rule and rule['reviewers']:
                            log_and_print(f"Found reviewers array in rule: {rule['reviewers']}", 'info')
                            for reviewer_obj in rule['reviewers']:
                                log_and_print(f"Processing reviewer object: {reviewer_obj}", 'info')
                                
                                # Use our new function to extract detailed reviewer information
                                reviewer_info = extract_reviewer_details(reviewer_obj)
                                if reviewer_info:
                                    reviewers.append(reviewer_info)
                            
                            log_and_print(f"Found {len(reviewers)} required reviewers for environment {env['name']}", 'info')
                    
                    # Extract AppRiskView settings
                    if rule.get('type') == 'app_risk_view':
                        app_risk_view_enabled = True
                        log_and_print(f"Found AppRiskView enabled for environment {env['name']}", 'info')
             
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
                'can_admins_bypass': env.get('can_admins_bypass', True),
                'app_risk_view_enabled': app_risk_view_enabled
            }
            
            log_and_print(f"Retrieved environment: {env['name']} with wait_timer: {wait_timer}, reviewers: {len(reviewers)}", 'info')
        
        if not environments:
            log_and_print(f"No environments configured in repository {repo}", 'warning')
        
        return environments
    except requests.exceptions.RequestException as e:
        log_and_print(f"Network error accessing environments for {repo}: {str(e)}", 'error')
        return None
    except Exception as e:
        if e.response.status_code == 500:
            log_and_print(f"Internal Server Error: {e.response.text}", 'error')
        else:
            log_and_print(f"Error accessing environments for {repo}: {str(e)}", 'error')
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

def create_environment(repo, env_name, config, token, cert_path=None):
    """Create or update an environment in the target repository"""
    # Log what we're about to do
    log_and_print(f"Creating environment {env_name} with config: wait_timer={config.get('wait_timer', 0)}, reviewers={len(config.get('reviewers', []))}", 'info')
    
    url = f"{TARGET_GITHUB_URL}/repos/{repo}/environments/{env_name}"
    
    headers = {
        'Authorization': f'token {token}',
        'Accept': 'application/vnd.github.v3+json'
    }
    
    # Create the full payload with all settings at once
    # GitHub API expects a specific structure for protection rules
    payload = {
        'can_admins_bypass': config.get('can_admins_bypass', True)
    }
    
    # Add wait timer if present
    if config.get('wait_timer', 0) > 0:
        payload['wait_timer'] = config['wait_timer']
        log_and_print(f"Adding wait_timer of {config['wait_timer']} minutes to payload", 'info')
    
    # Add reviewers if present
    if config.get('reviewers') and len(config['reviewers']) > 0:
        payload['reviewers'] = config['reviewers']
        
        # Only set prevent_self_review if we have reviewers
        if config.get('prevent_self_review') is not None:
            payload['prevent_self_review'] = config['prevent_self_review']
            
        log_and_print(f"Adding {len(config['reviewers'])} reviewers with prevent_self_review={config.get('prevent_self_review')} to payload", 'info')
    
    # Add deployment branch policy if present
    if config.get('deployment_branch_policy'):
        payload['deployment_branch_policy'] = config['deployment_branch_policy']
        log_and_print(f"Adding branch policy to payload", 'info')
    
    log_and_print(f"API Request URL: {url}", 'info')
    log_and_print(f"API Request Payload: {format_json_for_log(payload)}", 'info')
    
    max_retries = 3
    retry_count = 0
    
    while retry_count < max_retries:
        try:
            if cert_path:
                response = requests.put(url, headers=headers, json=payload, verify=cert_path)
            else:
                response = requests.put(url, headers=headers, json=payload)
        
            # Process response
            if response.status_code in [200, 201]:
                response_data = response.json()
                # Only show first 100 chars of response for logging to prevent line overlapping
                response_preview = str(response.text)[:100] + "..." if len(response.text) > 100 else response.text
                log_and_print(f"API Response: {response.status_code} - {response_preview}", 'info')
                
                # If we got here, the environment was created successfully
                log_and_print(f"Successfully created/updated environment {env_name}", 'success')
                return True
                
            else:
                log_and_print(f"Error: API call failed with status {response.status_code}", 'error')
                log_and_print(f"Error details: {response.text}", 'error')
                return False
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 500:
                retry_count += 1
                log_and_print(f"Received 500 error, retrying ({retry_count}/{max_retries}): {e.response.text[:80]}...", 'warning')
                time.sleep(2)  # Wait before retrying
                if retry_count >= max_retries:
                    log_and_print(f"Error creating environment {env_name} after {max_retries} retries: {str(e)}", 'error')
                    return False
            else:
                log_and_print(f"Error creating environment {env_name}: {str(e)}", 'error')
                
                # If we got a 422 error, try to create with just the admins bypass setting
                if e.response.status_code == 422:
                    log_and_print(f"Received 422 error, trying to create with minimal settings", 'warning')
                    return create_environment_incrementally(repo, env_name, config, token, cert_path)
                
                return False
        except Exception as e:
            log_and_print(f"Unexpected error creating environment {env_name}: {str(e)}", 'error')
            return False
    
    return False  # Should not reach here

def create_environment_incrementally(repo, env_name, config, token, cert_path=None):
    """Create environment with incremental updates for each setting"""
    log_and_print(f"Creating environment {env_name} incrementally", 'info')
    
    url = f"{TARGET_GITHUB_URL}/repos/{repo}/environments/{env_name}"
    headers = {
        'Authorization': f'token {token}',
        'Accept': 'application/vnd.github.v3+json'
    }
    
    # Start with just the basic environment configuration
    basic_payload = {
        'can_admins_bypass': config.get('can_admins_bypass', True)
    }
    
    log_and_print(f"Creating basic environment with payload: {format_json_for_log(basic_payload)}", 'info')
    
    try:
        if cert_path:
            response = requests.put(url, headers=headers, json=basic_payload, verify=cert_path)
        else:
            response = requests.put(url, headers=headers, json=basic_payload)
        
        response.raise_for_status()
        # Only show first 100 chars of response for logging to prevent line overlapping
        response_preview = str(response.text)[:100] + "..." if len(response.text) > 100 else response.text
        log_and_print(f"API Response: {response.status_code} - {response_preview}", 'info')
        log_and_print(f"Basic environment created successfully", 'info')
    except Exception as e:
        log_and_print(f"Error creating basic environment: {str(e)}", 'error')
        return False
    
    # Add a small delay between API calls to avoid rate limiting
    time.sleep(1)
    
    # Now try each setting separately
    success = True
    
    # Try wait timer
    if config.get('wait_timer', 0) > 0:
        wait_timer_payload = {
            'wait_timer': config['wait_timer']
        }
        
        log_and_print(f"Setting wait timer with payload: {format_json_for_log(wait_timer_payload)}", 'info')
        
        try:
            if cert_path:
                response = requests.put(url, headers=headers, json=wait_timer_payload, verify=cert_path)
            else:
                response = requests.put(url, headers=headers, json=wait_timer_payload)
            
            response.raise_for_status()
            # Only show first 100 chars of response for logging to prevent line overlapping
            response_preview = str(response.text)[:100] + "..." if len(response.text) > 100 else response.text
            log_and_print(f"API Response: {response.status_code} - {response_preview}", 'info')
            log_and_print(f"Wait timer set successfully", 'info')
        except Exception as e:
            log_and_print(f"Error setting wait timer: {str(e)}", 'warning')
            success = False
        
        # Add a small delay between API calls to avoid rate limiting
        time.sleep(1)
    
    # Try reviewers
    if config.get('reviewers') and len(config['reviewers']) > 0:
        reviewers_payload = {
            'reviewers': config['reviewers']
        }
        
        # Only add prevent_self_review if we have reviewers
        if config.get('prevent_self_review') is not None:
            reviewers_payload['prevent_self_review'] = config['prevent_self_review']
        
        log_and_print(f"Setting reviewers with payload: {format_json_for_log(reviewers_payload)}", 'info')
        
        try:
            if cert_path:
                response = requests.put(url, headers=headers, json=reviewers_payload, verify=cert_path)
            else:
                response = requests.put(url, headers=headers, json=reviewers_payload)
            
            response.raise_for_status()
            # Only show first 100 chars of response for logging to prevent line overlapping
            response_preview = str(response.text)[:100] + "..." if len(response.text) > 100 else response.text
            log_and_print(f"API Response: {response.status_code} - {response_preview}", 'info')
            log_and_print(f"Reviewers set successfully", 'info')
        except Exception as e:
            log_and_print(f"Error setting reviewers in bulk: {str(e)}", 'warning')
            log_and_print(f"Trying to set reviewers individually as fallback", 'info')
            
            # Try setting reviewers individually as a fallback
            if not set_reviewers_individually(repo, env_name, config['reviewers'], token, cert_path):
                log_and_print(f"Failed to set reviewers individually", 'error')
                success = False
            
        # Add a small delay between API calls to avoid rate limiting
        time.sleep(1)
    
    # Try branch policy
    if config.get('deployment_branch_policy'):
        branch_policy_payload = {
            'deployment_branch_policy': config['deployment_branch_policy']
        }
        
        log_and_print(f"Setting branch policy with payload: {format_json_for_log(branch_policy_payload)}", 'info')
        
        try:
            if cert_path:
                response = requests.put(url, headers=headers, json=branch_policy_payload, verify=cert_path)
            else:
                response = requests.put(url, headers=headers, json=branch_policy_payload)
            
            response.raise_for_status()
            # Only show first 100 chars of response for logging to prevent line overlapping
            response_preview = str(response.text)[:100] + "..." if len(response.text) > 100 else response.text
            log_and_print(f"API Response: {response.status_code} - {response_preview}", 'info')
            log_and_print(f"Branch policy set successfully", 'info')
        except Exception as e:
            log_and_print(f"Error setting branch policy: {str(e)}", 'warning')
            success = False
        
        # Add a small delay between API calls to avoid rate limiting
        time.sleep(1)
    
    # Try AppRiskView
    if config.get('app_risk_view_enabled'):
        # The GitHub API might require a different payload structure for AppRiskView
        # Try with a protection_rules approach
        app_risk_view_payload = {
            'protection_rules': [
                {
                    'type': 'app_risk_view'
                }
            ]
        }
        
        log_and_print(f"Setting AppRiskView with payload: {format_json_for_log(app_risk_view_payload)}", 'info')
        
        try:
            if cert_path:
                response = requests.put(url, headers=headers, json=app_risk_view_payload, verify=cert_path)
            else:
                response = requests.put(url, headers=headers, json=app_risk_view_payload)
            
            response.raise_for_status()
            # Only show first 100 chars of response for logging to prevent line overlapping
            response_preview = str(response.text)[:100] + "..." if len(response.text) > 100 else response.text
            log_and_print(f"API Response: {response.status_code} - {response_preview}", 'info')
            log_and_print(f"AppRiskView set successfully", 'info')
        except Exception as e:
            log_and_print(f"Error setting AppRiskView: {str(e)}", 'warning')
            # Try alternative approach - sometimes GitHub API requires a specific format
            try:
                alt_payload = {
                    'deployment_protection_rules': {
                        'app_risk_view_enabled': True
                    }
                }
                log_and_print(f"Trying alternative AppRiskView payload: {format_json_for_log(alt_payload)}", 'info')
                
                if cert_path:
                    response = requests.put(url, headers=headers, json=alt_payload, verify=cert_path)
                else:
                    response = requests.put(url, headers=headers, json=alt_payload)
                
                response.raise_for_status()
                response_preview = str(response.text)[:100] + "..." if len(response.text) > 100 else response.text
                log_and_print(f"API Response: {response.status_code} - {response_preview}", 'info')
                log_and_print(f"AppRiskView set successfully with alternative payload", 'info')
            except Exception as e2:
                log_and_print(f"Error setting AppRiskView with alternative payload: {str(e2)}", 'warning')
                log_and_print(f"AppRiskView could not be set via API. This may require manual configuration in the GitHub UI.", 'warning')
                log_and_print(f"This is not considered a critical error and the migration will continue.", 'warning')
                # Don't mark as failure since this is the optional feature
                # success = False
        
        # Add a small delay between API calls to avoid rate limiting
        time.sleep(1)
    
    if success:
        log_and_print(f"Successfully created/updated environment {env_name} with all settings", 'success')
    else:
        log_and_print(f"Environment {env_name} created but some settings could not be applied", 'warning')
    
    return success

def set_reviewers_individually(repo, env_name, reviewers, token, cert_path=None):
    """Set reviewers individually for an environment as a fallback method"""
    log_and_print(f"Setting reviewers individually for environment {env_name}", 'info')
    
    if not reviewers or len(reviewers) == 0:
        log_and_print(f"No reviewers to set", 'warning')
        return True
    
    url = f"{TARGET_GITHUB_URL}/repos/{repo}/environments/{env_name}"
    headers = {
        'Authorization': f'token {token}',
        'Accept': 'application/vnd.github.v3+json'
    }
    
    success = True
    
    # Try each reviewer individually
    for reviewer in reviewers:
        reviewer_payload = {
            'reviewers': [reviewer]
        }
        
        log_and_print(f"Setting individual reviewer with payload: {format_json_for_log(reviewer_payload)}", 'info')
        
        try:
            if cert_path:
                response = requests.put(url, headers=headers, json=reviewer_payload, verify=cert_path)
            else:
                response = requests.put(url, headers=headers, json=reviewer_payload)
            
            response.raise_for_status()
            log_and_print(f"Reviewer set successfully: {reviewer}", 'info')
        except Exception as e:
            log_and_print(f"Error setting reviewer {reviewer}: {str(e)}", 'warning')
            success = False
        
        # Add a small delay between API calls to avoid rate limiting
        time.sleep(1)
    
    return success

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

def get_user_id_by_login(login, token, cert_path=None):
    """Get a user's ID by their login name using the GitHub API"""
    url = f"{TARGET_GITHUB_URL}/users/{login}"
    headers = {
        'Authorization': f'token {token}',
        'Accept': 'application/vnd.github.v3+json'
    }
    
    try:
        if cert_path:
            response = requests.get(url, headers=headers, verify=cert_path)
        else:
            response = requests.get(url, headers=headers)
        
        response.raise_for_status()
        user_data = response.json()
        if 'id' in user_data:
            log_and_print(f"Found ID {user_data['id']} for user {login}", 'info')
            return user_data['id']
        else:
            log_and_print(f"User found but no ID returned for {login}", 'warning')
            return None
    except Exception as e:
        log_and_print(f"Error getting user ID for {login}: {str(e)}", 'error')
        return None

def get_team_id_by_name(org, team_name, token, cert_path=None):
    """Get a team's ID by its name using the GitHub API"""
    # First, get all teams in the org
    url = f"{TARGET_GITHUB_URL}/orgs/{org}/teams"
    headers = {
        'Authorization': f'token {token}',
        'Accept': 'application/vnd.github.v3+json'
    }
    
    try:
        if cert_path:
            response = requests.get(url, headers=headers, verify=cert_path)
        else:
            response = requests.get(url, headers=headers)
        
        response.raise_for_status()
        teams = response.json()
        
        # Look for the matching team name
        for team in teams:
            if team.get('name') == team_name or team.get('slug') == team_name:
                log_and_print(f"Found ID {team['id']} for team {team_name} in org {org}", 'info')
                return team['id']
        
        log_and_print(f"No team found with name {team_name} in org {org}", 'warning')
        return None
    except Exception as e:
        log_and_print(f"Error getting team ID for {team_name} in org {org}: {str(e)}", 'error')
        return None

def get_user_login_by_id(user_id, token, cert_path=None):
    """Get a user's login by their ID using the GitHub API"""
    # GitHub API doesn't have a direct endpoint to get user by ID
    # We'll need to use the GraphQL API for this
    url = f"{SOURCE_GITHUB_URL}/graphql"
    headers = {
        'Authorization': f'token {token}',
        'Accept': 'application/vnd.github.v3+json'
    }
    
    # GraphQL query to get user login by ID
    query = """
    query($id: ID!) {
      node(id: $id) {
        ... on User {
          login
        }
      }
    }
    """
    
    # Convert numeric ID to base64 encoded GraphQL ID format
    # GitHub's GraphQL API uses base64 encoded IDs in the format "04:User12345"
    graphql_id = f"04:User{user_id}"
    encoded_id = base64.b64encode(graphql_id.encode()).decode()
    
    variables = {
        "id": encoded_id
    }
    
    payload = {
        "query": query,
        "variables": variables
    }
    
    try:
        if cert_path:
            response = requests.post(url, headers=headers, json=payload, verify=cert_path)
        else:
            response = requests.post(url, headers=headers, json=payload)
        
        response.raise_for_status()
        result = response.json()
        
        if result.get('data') and result['data'].get('node') and result['data']['node'].get('login'):
            login = result['data']['node']['login']
            log_and_print(f"Found login {login} for user ID {user_id}", 'info')
            return login
        else:
            log_and_print(f"User ID {user_id} found but no login returned", 'warning')
            return None
    except Exception as e:
        log_and_print(f"Error getting user login for ID {user_id}: {str(e)}", 'error')
        return None

def get_team_name_by_id(org, team_id, token, cert_path=None):
    """Get a team's name by its ID using the GitHub API"""
    # GitHub API doesn't have a direct endpoint to get team by ID
    # We'll need to use the GraphQL API for this
    url = f"{SOURCE_GITHUB_URL}/graphql"
    headers = {
        'Authorization': f'token {token}',
        'Accept': 'application/vnd.github.v3+json'
    }
    
    # GraphQL query to get team name by ID
    query = """
    query($id: ID!) {
      node(id: $id) {
        ... on Team {
          name
          slug
        }
      }
    }
    """
    
    # Convert numeric ID to base64 encoded GraphQL ID format
    # GitHub's GraphQL API uses base64 encoded IDs in the format "04:Team12345"
    graphql_id = f"04:Team{team_id}"
    encoded_id = base64.b64encode(graphql_id.encode()).decode()
    
    variables = {
        "id": encoded_id
    }
    
    payload = {
        "query": query,
        "variables": variables
    }
    
    try:
        if cert_path:
            response = requests.post(url, headers=headers, json=payload, verify=cert_path)
        else:
            response = requests.post(url, headers=headers, json=payload)
        
        response.raise_for_status()
        result = response.json()
        
        if result.get('data') and result['data'].get('node'):
            team_data = result['data']['node']
            if team_data.get('name'):
                log_and_print(f"Found name {team_data['name']} for team ID {team_id}", 'info')
                return team_data['name']
            elif team_data.get('slug'):
                log_and_print(f"Found slug {team_data['slug']} for team ID {team_id}", 'info')
                return team_data['slug']
        
        log_and_print(f"Team ID {team_id} found but no name returned", 'warning')
        return None
    except Exception as e:
        log_and_print(f"Error getting team name for ID {team_id}: {str(e)}", 'error')
        return None

def extract_reviewer_details(reviewer_obj):
    """Extract detailed reviewer information from GitHub API response"""
    reviewer_info = {}
    
    # Extract reviewer type
    reviewer_type = reviewer_obj.get('type')
    if not reviewer_type:
        log_and_print(f"No reviewer type found in object: {reviewer_obj}", 'warning')
        return None
    
    reviewer_info['type'] = reviewer_type
    
    # Extract reviewer data
    if 'reviewer' in reviewer_obj:
        reviewer_data = reviewer_obj.get('reviewer', {})
        log_and_print(f"Found reviewer data from 'reviewer' field: {reviewer_data}", 'info')
    else:
        # GitHub may directly include reviewer data at the top level
        reviewer_data = reviewer_obj
        log_and_print(f"Using reviewer object directly: {reviewer_data}", 'info')
    
    # Extract ID if available
    if 'id' in reviewer_data:
        reviewer_info['id'] = reviewer_data['id']
        log_and_print(f"Using ID for reviewer: {reviewer_data['id']}", 'info')
    
    # Extract name/login if available
    if 'login' in reviewer_data:
        reviewer_info['name'] = reviewer_data['login']
        log_and_print(f"Using login for reviewer: {reviewer_data['login']}", 'info')
    elif 'name' in reviewer_data:
        reviewer_info['name'] = reviewer_data['name']
        log_and_print(f"Using name for reviewer: {reviewer_data['name']}", 'info')
    
    # Only return reviewer info if we have at least one identifier
    if 'id' in reviewer_info or 'name' in reviewer_info:
        return reviewer_info
    else:
        log_and_print(f"No valid identifier (id, login, name) found for reviewer: {reviewer_data}", 'warning')
        return None

def migrate_environment(source_repo, target_repo, env_name, env_data, source_token, target_token):
    log_and_print(f"Migrating environment: {env_name}", 'info')
    
    # Get the protection rules from environment data
    # In our flattened structure we already have these fields ready to use
    wait_timer = env_data.get('wait_timer', 0)
    prevent_self_review = env_data.get('prevent_self_review', False)
    source_reviewers = env_data.get('reviewers', [])
    branch_policy = env_data.get('deployment_branch_policy', None)
    can_admins_bypass = env_data.get('can_admins_bypass', True)
    app_risk_view_enabled = env_data.get('app_risk_view_enabled', False)
    
    log_and_print(f"Full environment data: {format_json_for_log(env_data)}", 'info')

    # Process reviewers - always lookup IDs in target environment based on names/logins
    target_reviewers = []
    source_org = source_repo.split('/')[0]
    target_org = target_repo.split('/')[0]
    
    for reviewer in source_reviewers:
        reviewer_type = reviewer.get('type')
        log_and_print(f"------------Reviewing reviewer: {reviewer}", 'info')
        log_and_print(f"------------Reviewing reviewer type: {reviewer_type}", 'info')
        
        if reviewer_type == 'User':
            log_and_print(f"USER_REVIEWER: {reviewer}", 'info')
            # For users, prioritize login name and look up ID
            if 'name' in reviewer:
                login = reviewer['name']
                log_and_print(f"Looking up ID for user login: {login}", 'info')
                
                # Look up the user ID in the target GitHub instance
                user_id = get_user_id_by_login(login, target_token, TARGET_VERIFY_SSL)
                if user_id:
                    target_reviewers.append({'type': reviewer_type, 'id': user_id})
                else:
                    # Fallback to using login name if ID lookup fails
                    target_reviewers.append({'type': reviewer_type, 'name': login})
                    log_and_print(f"Using login name as fallback: {login}", 'warning')
            elif 'id' in reviewer:
                # If we only have ID, try to get the login from the source GitHub
                id = reviewer['id']
                log_and_print(f"Only have ID {id} for user, attempting to get login name", 'info')
                
                # Try to get the login name from the source GitHub
                login = get_user_login_by_id(id, source_token, SOURCE_VERIFY_SSL)
                if login:
                    # Now look up the ID in the target GitHub
                    user_id = get_user_id_by_login(login, target_token, TARGET_VERIFY_SSL)
                    if user_id:
                        target_reviewers.append({'type': reviewer_type, 'id': user_id})
                    else:
                        # Fallback to using login name if ID lookup fails
                        target_reviewers.append({'type': reviewer_type, 'name': login})
                        log_and_print(f"Using login name as fallback: {login}", 'warning')
                else:
                    # If we can't get the login, use the ID directly as a last resort
                    target_reviewers.append({'type': reviewer_type, 'id': id})
                    log_and_print(f"Using ID directly as last resort: {id}", 'warning')
        
        elif reviewer_type == 'Team':
            # For teams, prioritize team name and look up ID
            if 'name' in reviewer:
                team_name = reviewer['name']
                log_and_print(f"Looking up ID for team name: {team_name} in org {target_org}", 'info')
                
                # Look up the team ID in the target GitHub instance
                team_id = get_team_id_by_name(target_org, team_name, target_token, TARGET_VERIFY_SSL)
                if team_id:
                    target_reviewers.append({'type': reviewer_type, 'id': team_id})
                else:
                    # Fallback to using name if ID lookup fails
                    target_reviewers.append({'type': reviewer_type, 'name': team_name})
                    log_and_print(f"Using team name as fallback: {team_name}", 'warning')
            elif 'id' in reviewer:
                # If we only have ID, try to get the name from the source GitHub
                id = reviewer['id']
                log_and_print(f"Only have ID {id} for team, attempting to get team name", 'info')
                
                # Try to get the team name from the source GitHub
                team_name = get_team_name_by_id(source_org, id, source_token, SOURCE_VERIFY_SSL)
                if team_name:
                    # Now look up the ID in the target GitHub
                    team_id = get_team_id_by_name(target_org, team_name, target_token, TARGET_VERIFY_SSL)
                    if team_id:
                        target_reviewers.append({'type': reviewer_type, 'id': team_id})
                    else:
                        # Fallback to using name if ID lookup fails
                        target_reviewers.append({'type': reviewer_type, 'name': team_name})
                        log_and_print(f"Using team name as fallback: {team_name}", 'warning')
                else:
                    # If we can't get the name, use the ID directly as a last resort
                    target_reviewers.append({'type': reviewer_type, 'id': id})
                    log_and_print(f"Using ID directly as last resort: {id}", 'warning')
    
    log_and_print(f"Processed {len(source_reviewers)} source reviewers into {len(target_reviewers)} target reviewers", 'info')
    
    # Create environment config object with the protection rules
    protection_rules = {
        "wait_timer": wait_timer,
        "can_admins_bypass": can_admins_bypass
    }
    
    # Only add reviewers if we have any
    if target_reviewers and len(target_reviewers) > 0:
        protection_rules["reviewers"] = target_reviewers
        protection_rules["prevent_self_review"] = prevent_self_review
    
    # Add branch policy if it exists
    if branch_policy:
        protection_rules["deployment_branch_policy"] = branch_policy
        log_and_print(f"Found branch policy: {branch_policy}", 'info')
    
    # Add AppRiskView settings if enabled
    if app_risk_view_enabled:
        protection_rules["app_risk_view_enabled"] = app_risk_view_enabled
        log_and_print(f"Found AppRiskView enabled: {app_risk_view_enabled}", 'info')
    
    log_and_print(f"Final environment configuration: {format_json_for_log(protection_rules)}", 'info')
    log_and_print(f"reviewers: {target_reviewers}", 'info')
    
    # Create environment with protection rules - Use incremental approach for better success with complex settings
    if not create_environment_incrementally(target_repo, env_name, protection_rules, target_token, cert_path=TARGET_VERIFY_SSL):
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
