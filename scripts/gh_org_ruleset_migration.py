#!/usr/bin/env python3

import os
import csv
import datetime
import argparse
import logging
import time
from github import Github
from github import Auth
from github.GithubException import GithubException, RateLimitExceededException, UnknownObjectException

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

def log_and_print(message, log_level='info'):
    """Write to log file and print to console with appropriate formatting"""
    RED = '\033[31m'
    GREEN = '\033[32m'
    ORANGE = '\033[38;5;214m'
    RESET = '\033[0m'
    log_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M%S')
    
    if log_level == 'error':
        logging.error(f": {message}")
        print(f"{RED}{log_datetime}: ERROR: {message} {RESET}")
    elif log_level == 'success':
        logging.info(f": {message}")
        print(f"{GREEN}{log_datetime}: SUCCESS: {message} {RESET}")
    elif log_level == 'warning':
        logging.warning(f": {message}")
        print(f"{ORANGE}{log_datetime}: WARNING: {message} {RESET}")
    else:
        logging.info(f": {message}")
        print(f"{log_datetime}: INFO: {message}")

def write_migration_summary(migration_summary_file_path, ruleset_name, status, rules_status=None, error_message=""):
    """Write migration status to CSV file"""
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    # Create the directory if it doesn't exist
    os.makedirs(os.path.dirname(migration_summary_file_path), exist_ok=True)
    
    # Check if file exists to write headers
    file_exists = os.path.isfile(migration_summary_file_path)
    
    with open(migration_summary_file_path, 'a', newline='') as csvfile:
        fieldnames = ['timestamp', 'ruleset_name', 'status', 'rules_migrated', 'rules_skipped', 'rules_failed', 'rule_details', 'error_message']
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        
        if not file_exists:
            writer.writeheader()
        
        # Initialize rule statistics
        rules_migrated = 0
        rules_skipped = 0
        rules_failed = 0
        rule_details = []
        
        # Process rule status if provided
        if rules_status:
            for rule_name, rule_status in rules_status.items():
                if rule_status.get('status') == 'success':
                    rules_migrated += 1
                    rule_details.append(f"{rule_name}: Successful")
                elif rule_status.get('status') == 'skipped':
                    rules_skipped += 1
                    rule_details.append(f"{rule_name}: Skipped - {rule_status.get('reason', 'Unknown reason')}")
                else:
                    rules_failed += 1
                    rule_details.append(f"{rule_name}: Failed - {rule_status.get('error', 'Unknown error')}")
        
        writer.writerow({
            'timestamp': timestamp,
            'ruleset_name': ruleset_name,
            'status': status,
            'rules_migrated': rules_migrated,
            'rules_skipped': rules_skipped,
            'rules_failed': rules_failed,
            'rule_details': '; '.join(rule_details) if rule_details else 'No rule details available',
            'error_message': error_message
        })

def handle_rate_limit(gh_client):
    """Handle GitHub API rate limiting"""
    rate_limit = gh_client.get_rate_limit()
    if rate_limit.core.remaining == 0:
        reset_timestamp = rate_limit.core.reset.timestamp()
        sleep_time = int(reset_timestamp - time.time()) + 1
        log_and_print(f"Rate limit exceeded. Waiting {sleep_time} seconds for reset...", "warning")
        time.sleep(sleep_time)
        return True
    return False

def get_rulesets(gh_client, org_name):
    """Get all rulesets from an organization"""
    try:
        log_and_print(f"Retrieving rulesets from organization {org_name}")
        org = gh_client.get_organization(org_name)
        
        # Use REST API directly to get all rulesets
        headers = {
            'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28'
        }
        
        # Get all organization rulesets
        url = f"{gh_client._Github__requester._Requester__base_url}/orgs/{org_name}/rulesets"
        response = gh_client._Github__requester.requestJsonAndCheck('GET', url, headers=headers)
        
        rulesets = response[0]
        log_and_print(f"Found {len(rulesets)} rulesets in organization {org_name}")
        return rulesets
    except RateLimitExceededException:
        handle_rate_limit(gh_client)
        return get_rulesets(gh_client, org_name)
    except Exception as e:
        log_and_print(f"Error getting rulesets for organization {org_name}: {str(e)}", "error")
        return []

def get_ruleset_rules(gh_client, org_name, ruleset_id):
    """Get all rules from a ruleset using REST API"""
    try:
        headers = {
            'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28'
        }
        
        # Get detailed ruleset information including rules
        url = f"{gh_client._Github__requester._Requester__base_url}/orgs/{org_name}/rulesets/{ruleset_id}"
        response = gh_client._Github__requester.requestJsonAndCheck('GET', url, headers=headers)
        
        ruleset_details = response[0]
        log_and_print(f"Retrieved details for ruleset: {ruleset_details.get('name', 'Unknown')}")
        return ruleset_details
    except RateLimitExceededException:
        handle_rate_limit(gh_client)
        return get_ruleset_rules(gh_client, org_name, ruleset_id)
    except Exception as e:
        log_and_print(f"Error getting rules for ruleset ID {ruleset_id}: {str(e)}", "error")
        return {}

def create_or_update_ruleset(gh_target, org_name, ruleset_data):
    """Create a new ruleset or update existing one in target organization using REST API"""
    try:
        headers = {
            'Accept': 'application/vnd.github+json',
            'X-GitHub-Api-Version': '2022-11-28'
        }
        
        # Get existing rulesets to check if this one exists
        url = f"{gh_target._Github__requester._Requester__base_url}/orgs/{org_name}/rulesets"
        response = gh_target._Github__requester.requestJsonAndCheck('GET', url, headers=headers)
        existing_rulesets = response[0]
        
        # Check if ruleset with same name exists
        existing_ruleset = next((r for r in existing_rulesets if r.get('name') == ruleset_data.get('name')), None)
        
        if existing_ruleset:
            ruleset_id = existing_ruleset.get('id')
            log_and_print(f"Ruleset '{ruleset_data.get('name')}' already exists (ID: {ruleset_id}), updating...", "warning")
            
            # Update existing ruleset
            update_url = f"{gh_target._Github__requester._Requester__base_url}/orgs/{org_name}/rulesets/{ruleset_id}"
            response = gh_target._Github__requester.requestJsonAndCheck('PUT', update_url, headers=headers, data=ruleset_data)
            return response[0]
        else:
            # Create new ruleset
            log_and_print(f"Creating new ruleset: {ruleset_data.get('name')}")
            response = gh_target._Github__requester.requestJsonAndCheck('POST', url, headers=headers, data=ruleset_data)
            return response[0]
            
    except RateLimitExceededException:
        handle_rate_limit(gh_target)
        return create_or_update_ruleset(gh_target, org_name, ruleset_data)
    except Exception as e:
        raise Exception(f"Error creating/updating ruleset: {str(e)}")

def migrate_ruleset(gh_source, source_org, ruleset, gh_target, target_org, summary_file):
    """Migrate a single ruleset from source to target organization"""
    try:
        ruleset_id = ruleset.get('id')
        ruleset_name = ruleset.get('name', f"Unknown-{ruleset_id}")
        
        log_and_print(f"Migrating ruleset: {ruleset_name} (ID: {ruleset_id})")
        
        # Get detailed ruleset information including rules
        ruleset_details = get_ruleset_rules(gh_source, source_org, ruleset_id)
        if not ruleset_details:
            error_msg = f"Could not retrieve details for ruleset {ruleset_name}"
            log_and_print(error_msg, "error")
            write_migration_summary(summary_file, ruleset_name, "failed", None, error_msg)
            return None
            
        # Prepare ruleset data for target
        # Extract only the necessary fields for creating a new ruleset
        ruleset_data = {
            "name": ruleset_details.get('name'),
            "target": ruleset_details.get('target'),
            "enforcement": ruleset_details.get('enforcement'),
            "bypass_actors": ruleset_details.get('bypass_actors', []),
            "conditions": ruleset_details.get('conditions', {}),
            "rules": ruleset_details.get('rules', [])
        }
        
        # Track rule status
        rules_status = {}
        for rule in ruleset_data.get('rules', []):
            rule_name = rule.get('type', 'unknown')
            rules_status[rule_name] = {"status": "success"}
        
        # Create or update ruleset in target organization
        target_ruleset = create_or_update_ruleset(gh_target, target_org, ruleset_data)
        
        if target_ruleset:
            log_and_print(f"Successfully migrated ruleset: {ruleset_name}", "success")
            write_migration_summary(summary_file, ruleset_name, "success", rules_status)
            return target_ruleset
        else:
            error_msg = f"Failed to create/update ruleset {ruleset_name} in target organization"
            log_and_print(error_msg, "error")
            write_migration_summary(summary_file, ruleset_name, "failed", None, error_msg)
            return None
        
    except Exception as e:
        error_msg = f"Failed to migrate ruleset {ruleset.get('name', 'Unknown')}: {str(e)}"
        log_and_print(error_msg, "error")
        write_migration_summary(summary_file, ruleset.get('name', 'Unknown'), "failed", None, error_msg)
        return None

def migrate_rulesets(gh_source, gh_target, source_org, target_org, rulesets_to_migrate=None):
    """Migrate rulesets from source to target organization"""
    log_and_print(f"Starting ruleset migration from {source_org} to {target_org}")
    
    # Get the output folder from main args
    output_folder = args.output_folder if 'args' in globals() else './output'
    os.makedirs(output_folder, exist_ok=True)
    
    # Create summary file
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')
    summary_file = f"{output_folder}/RULESET_MIGRATION_STATUS_{current_datetime}.csv"
    
    try:
        # Get source rulesets
        source_rulesets = get_rulesets(gh_source, source_org)
        
        if not source_rulesets:
            log_and_print(f"No rulesets found in source organization: {source_org}", "warning")
            return
        
        log_and_print(f"Found {len(source_rulesets)} rulesets in source organization {source_org}")
            
        # Filter rulesets if specific ones are requested
        if rulesets_to_migrate:
            filtered_rulesets = []
            for ruleset in source_rulesets:
                if ruleset.get('name') in rulesets_to_migrate:
                    filtered_rulesets.append(ruleset)
            source_rulesets = filtered_rulesets
            log_and_print(f"Filtered to {len(source_rulesets)} requested rulesets")
            
        # Migrate each ruleset
        for ruleset in source_rulesets:
            migrate_ruleset(gh_source, source_org, ruleset, gh_target, target_org, summary_file)
            
        log_and_print(f"Ruleset migration completed from {source_org} to {target_org}", "success")
            
    except Exception as e:
        log_and_print(f"Error during ruleset migration: {str(e)}", "error")

def main():
    global SOURCE_TOKEN, TARGET_TOKEN, SOURCE_VERIFY_SSL, TARGET_VERIFY_SSL
    
    parser = argparse.ArgumentParser(description="Migrate rulesets between GitHub organizations")
    parser.add_argument('-so', '--source_org', type=str, required=True, help="Source GitHub organization name")
    parser.add_argument('-to', '--target_org', type=str, required=True, help="Target GitHub organization name")
    parser.add_argument('-st', '--source_token_env', type=str, required=True, help="Environment variable name for Source GitHub token")
    parser.add_argument('-dt', '--target_token_env', type=str, required=True, help="Environment variable name for Target GitHub token")
    parser.add_argument('-sc', '--source_cert_path', type=str, help="Path to Source GitHub certificate")
    parser.add_argument('-tc', '--target_cert_path', type=str, help="Path to Target GitHub certificate")
    parser.add_argument('-r', '--rulesets', type=str, help="Comma-separated list of ruleset names to migrate (optional, migrates all rulesets if not specified)")
    parser.add_argument('-o', '--output_folder', type=str, default='./output', help="Output folder for logs and summary")
    
    args = parser.parse_args()
    
    # Create output directory if it doesn't exist
    os.makedirs(args.output_folder, exist_ok=True)
    
    # Setup logging
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')
    migration_summary_file_path = f"{args.output_folder}/RULESET_MIGRATION_STATUS_{current_datetime}.csv"
    logging.basicConfig(
        filename=f"{args.output_folder}/RULESET_MIGRATION_LOG_{current_datetime}.log",
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )
    
    # Get GitHub tokens
    SOURCE_TOKEN = os.getenv(args.source_token_env)
    if not SOURCE_TOKEN:
        raise ValueError(f"Environment variable '{args.source_token_env}' not set or empty")
    
    TARGET_TOKEN = os.getenv(args.target_token_env)
    if not TARGET_TOKEN:
        raise ValueError(f"Environment variable '{args.target_token_env}' not set or empty")
    
    # Update SSL verification settings
    SOURCE_VERIFY_SSL = args.source_cert_path if args.source_cert_path else True
    TARGET_VERIFY_SSL = args.target_cert_path if args.target_cert_path else True
    
    try:
        # Initialize GitHub clients
        gh_source = Github(base_url=GH_SOURCE_BASE_API_URL, auth=Auth.Token(str(SOURCE_TOKEN)), verify=SOURCE_VERIFY_SSL)
        gh_target = Github(base_url=GH_TARGET_BASE_API_URL, auth=Auth.Token(str(TARGET_TOKEN)), verify=TARGET_VERIFY_SSL)
        
        # Parse rulesets list if provided
        rulesets_to_migrate = [r.strip() for r in args.rulesets.split(',')] if args.rulesets else None
    
        # Start migration
        migrate_rulesets(
            gh_source,
            gh_target,
            args.source_org,
            args.target_org,
            rulesets_to_migrate
        )
        
    except Exception as e:
        log_and_print(f"Fatal error: {str(e)}", "error")
        raise
    finally:
        if 'gh_source' in locals():
            gh_source.close()
        if 'gh_target' in locals():
            gh_target.close()

if __name__ == "__main__":
    main()
