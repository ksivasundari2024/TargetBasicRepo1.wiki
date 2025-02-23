#!/usr/bin/env python3

import os
import sys
import argparse
import logging
from datetime import datetime
from github import Github, GithubException
import configparser
import json
import re


def setup_logging(output_dir):
    """Setup logging configuration"""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = os.path.join(output_dir, f"github_settings_{timestamp}.log")
    os.makedirs(output_dir, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler(log_file),
            logging.StreamHandler(sys.stdout)
        ]
    )

def log_and_print(message, level="info"):
    """Log message with color coding"""
    # ANSI color codes for logging
    RED = '\033[91m'
    GREEN = '\033[92m'
    ORANGE = '\033[93m'
    RESET = '\033[0m'
    log_datetime = datetime.now().strftime("%d%b%Y_%H%M%S")
    if level == 'error':
        logging.error(message)
        print(f"{RED}{log_datetime}: ERROR: {message}{RESET}")
    elif level == 'success':
        logging.info(message)
        print(f"{GREEN}{log_datetime}: SUCCESS: {message}{RESET}")
    elif level == 'warning':
        logging.warning(message)
        print(f"{ORANGE}{log_datetime}: WARNING: {message}{RESET}")
    else:
        logging.info(message)
        print(f"{log_datetime}: INFO: {message}")

def load_properties(file_path):
    """Load properties from file"""
    config = configparser.ConfigParser()
    config.read(file_path)
    
    properties = {}
    for section in config.sections():
        properties[section] = {}
        for key, value in config[section].items():
            if ',' in value:
                properties[section][key] = [v.strip() for v in value.split(',')]
            elif value.lower() in ['true', 'false']:
                properties[section][key] = value.lower() == 'true'
            elif value.isdigit():
                properties[section][key] = int(value)
            else:
                properties[section][key] = value
    
    return properties

def setup_branch_protection(repo, branch_name, protection_settings, custom_settings):
    """Setup branch protection rules"""
    try:
        # Check if branch exists
        try:
            branch = repo.get_branch(branch_name)
        except GithubException as e:
            if e.status == 404:
                log_and_print(f"Branch {branch_name} not found, skipping protection rules", "warning")
                return
            raise
        
        # Get review teams
        review_teams = []
        bypass_teams = []
        try:
            org = repo.organization
            for team_name in custom_settings.get('review_teams', []):
                try:
                    team = org.get_team_by_slug(team_name)
                    review_teams.append(team)
                except GithubException as e:
                    if e.status == 404:
                        log_and_print(f"Review team {team_name} not found, skipping", "warning")
                    else:
                        raise
                        
            for team_name in custom_settings.get('bypass_teams', []):
                try:
                    team = org.get_team_by_slug(team_name)
                    bypass_teams.append(team)
                except GithubException as e:
                    if e.status == 404:
                        log_and_print(f"Bypass team {team_name} not found, skipping", "warning")
                    else:
                        raise
        except GithubException as e:
            log_and_print(f"Failed to get teams: {str(e)}", "error")
            return
        
        # First update basic protection
        try:
            # Update basic branch protection
            branch.edit_protection(
                strict=protection_settings.get('strict_status_checks', True),
                contexts=custom_settings.get('status_checks', []),
                enforce_admins=protection_settings.get('enforce_admins', True),
                required_linear_history=protection_settings.get('required_linear_history', True),
                allow_force_pushes=protection_settings.get('allow_force_pushes', False),
                allow_deletions=protection_settings.get('allow_deletions', False)
            )
            log_and_print(f"Updated basic protection rules for {branch_name}", "success")
            
            # Update pull request review settings
            branch.edit_required_pull_request_reviews(
                dismiss_stale_reviews=protection_settings.get('dismiss_stale_reviews', True),
                require_code_owner_reviews=protection_settings.get('require_code_owner_reviews', True),
                required_approving_review_count=protection_settings.get('required_approving_review_count', 2),
                dismissal_teams=review_teams if review_teams else None,
                bypass_pull_request_allowances=bypass_teams if bypass_teams else None
            )
            log_and_print(f"Updated pull request review rules for {branch_name}", "success")
            
        except GithubException as e:
            log_and_print(f"Failed to update branch protection for {branch_name}: {str(e)}", "error")
            return
        
    except GithubException as e:
        if e.status == 404:
            log_and_print(f"Branch {branch_name} not found", "warning")
        else:
            log_and_print(f"Failed to update branch protection for {branch_name}: {str(e)}", "error")

def setup_repository_ruleset(repo, ruleset_settings, custom_settings):
    """Setup repository rulesets"""
    try:
        # Create ruleset for each branch pattern
        for branch_type, pattern in ruleset_settings.items():
            if not pattern or not branch_type.endswith('_branch_pattern'):
                continue
                
            branch_name = branch_type.replace('_branch_pattern', '')
            ruleset_config = {
                "name": f"{branch_name} branch ruleset",
                "target": "branch",
                "enforcement": "active",
                "conditions": {
                    "ref_name": {"include": [pattern], "exclude": []}
                },
                "rules": {
                    "creation": True,
                    "update": True,
                    "deletion": not custom_settings.get('prevent_branch_deletion', True),
                    "required_linear_history": True,
                    "required_signatures": True,
                    "pull_request": {
                        "required": True,
                        "dismiss_stale_reviews": True,
                        "require_code_owner_review": custom_settings.get('require_review_from_code_owners', True),
                        "require_last_push_approval": True,
                        "required_approving_review_count": 2
                    }
                }
            }
            
            repo.create_ruleset(ruleset_config)
            log_and_print(f"Created ruleset for {branch_name} branches", "success")
        
        return True
    except GithubException as e:
        log_and_print(f"Failed to setup repository ruleset: {str(e)}", "error")
        return False

def setup_code_owners(repo, custom_settings):
    """Setup CODEOWNERS file"""
    try:
        if custom_settings.get('code_owners_enabled', True):
            code_owners_content = custom_settings.get('code_owners', '')
            if code_owners_content:
                repo.create_file(
                    ".github/CODEOWNERS",
                    "Add CODEOWNERS file",
                    code_owners_content,
                    branch=custom_settings.get('default_branch', 'main')
                )
                log_and_print("Created CODEOWNERS file", "success")
        return True
    except GithubException as e:
        log_and_print(f"Failed to create CODEOWNERS file: {str(e)}", "error")
        return False

def setup_teams(repo, custom_settings):
    """Setup team permissions"""
    try:
        # Setup admin teams
        admin_team = custom_settings.get('admin_team')
        if admin_team:
            repo.add_to_collaborators(admin_team, permission='admin')
        
        # Setup maintainer teams
        maintainer_teams = custom_settings.get('maintainer_teams', [])
        for team in maintainer_teams:
            repo.add_to_collaborators(team, permission='maintain')
        
        # Setup review teams with write access
        review_teams = custom_settings.get('review_teams', [])
        for team in review_teams:
            if team not in maintainer_teams:
                repo.add_to_collaborators(team, permission='write')
        
        return True
    except GithubException as e:
        log_and_print(f"Failed to setup teams: {str(e)}", "error")
        return False

def update_repository_settings(gh_client, org_name, repo_name, properties):
    """Update repository settings"""
    try:
        org = gh_client.get_organization(org_name)
        repo = org.get_repo(repo_name)
        
        changes = []
        errors = []
        
        # Basic repository settings
        repo_settings = properties.get('repository', {})
        try:
            repo.edit(
                visibility=repo_settings.get('visibility', 'private'),
                default_branch=repo_settings.get('default_branch', 'main'),
                allow_merge_commit=repo_settings.get('allow_merge_commit', False),
                allow_squash_merge=repo_settings.get('allow_squash_merge', True),
                allow_rebase_merge=repo_settings.get('allow_rebase_merge', True),
                delete_branch_on_merge=repo_settings.get('delete_branch_on_merge', True)
            )
            changes.append("Updated basic repository settings")
        except GithubException as e:
            errors.append(f"Failed to update basic settings: {str(e)}")
        
        # Branch protection rules
        protection_settings = properties.get('branch_protection', {})
        custom_settings = properties.get('custom', {})
        protected_branches = protection_settings.get('protected_branches', ['main'])
        
        if isinstance(protected_branches, str):
            protected_branches = [protected_branches]
            
        for branch_pattern in protected_branches:
            if '*' in branch_pattern:
                pattern = branch_pattern.replace('*', '.*')
                for branch in repo.get_branches():
                    if re.match(pattern, branch.name):
                        if setup_branch_protection(repo, branch.name, protection_settings, custom_settings):
                            changes.append(f"Protected branch: {branch.name}")
                        else:
                            errors.append(f"Failed to protect branch: {branch.name}")
            else:
                if setup_branch_protection(repo, branch_pattern, protection_settings, custom_settings):
                    changes.append(f"Protected branch: {branch_pattern}")
                else:
                    errors.append(f"Failed to protect branch: {branch_pattern}")
        
        # Repository rulesets
        ruleset_settings = properties.get('rulesets', {})
        if setup_repository_ruleset(repo, ruleset_settings, custom_settings):
            changes.append("Setup repository rulesets")
        else:
            errors.append("Failed to setup repository rulesets")
        
        # Team permissions
        if setup_teams(repo, custom_settings):
            changes.append("Setup team permissions")
        else:
            errors.append("Failed to setup team permissions")
        
        # CODEOWNERS file
        if setup_code_owners(repo, custom_settings):
            changes.append("Setup CODEOWNERS file")
        else:
            errors.append("Failed to setup CODEOWNERS file")
        
        # Generate summary
        if changes:
            log_and_print("\nSuccessfully updated repository settings:", "success")
            for change in changes:
                log_and_print(f"  - {change}", "success")
        
        if errors:
            log_and_print("\nErrors occurred:", "error")
            for error in errors:
                log_and_print(f"  - {error}", "error")
                
        return len(errors) == 0
        
    except GithubException as e:
        log_and_print(f"Error accessing repository {repo_name}: {str(e)}", "error")
        return False
    except Exception as e:
        log_and_print(f"Unexpected error: {str(e)}", "error")
        return False

def main():
    parser = argparse.ArgumentParser(description='GitHub Repository Settings Manager')
    parser.add_argument('-t', '--token', help='GitHub token (can also be set via GITHUB_TOKEN env var)')
    parser.add_argument('-o', '--org', required=True, help='GitHub organization name')
    parser.add_argument('-r', '--repo', required=True, help='GitHub repository name')
    parser.add_argument('-p', '--properties', required=True, help='Path to properties file')
    parser.add_argument('-c', '--cert', help='Path to SSL certificate for GitHub Enterprise (can also be set via GITHUB_CERT_PATH env var)')
    parser.add_argument('-u', '--output', default='output', help='Output directory for logs')
    
    args = parser.parse_args()
    
    setup_logging(args.output)
    
    try:
        # Get token from args or environment variable
        token = args.token or os.getenv('GITHUB_TOKEN')
        if not token:
            log_and_print("GitHub token not provided. Set via -t argument or GITHUB_TOKEN environment variable", "error")
            sys.exit(1)
            
        # Get cert path from args or environment variable
        cert_path = args.cert or os.getenv('GITHUB_CERT_PATH')
        
        gh = Github(base_url="https://api.github.com", login_or_token=token, verify=cert_path) if cert_path else Github(token)
        
        log_and_print(f"Loading properties from {args.properties}")
        properties = load_properties(args.properties)
        
        log_and_print(f"Updating settings for repository: {args.repo}")
        success = update_repository_settings(gh, args.org, args.repo, properties)
        
        if success:
            log_and_print("Repository settings updated successfully", "success")
            sys.exit(0)
        else:
            log_and_print("Repository settings update completed with errors", "error")
            sys.exit(1)
            
    except Exception as e:
        log_and_print(f"Error: {str(e)}", "error")
        sys.exit(1)
    finally:
        if 'gh' in locals():
            gh.close()

if __name__ == "__main__":
    main()
