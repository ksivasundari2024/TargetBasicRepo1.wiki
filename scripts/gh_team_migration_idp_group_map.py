import os
import csv
import datetime
import argparse
import logging
import time
from github import Github
from github import Auth
from github.GithubException import GithubException, RateLimitExceededException, UnknownObjectException
import re
import sys
import requests

# GitHub API base URLs
GH_SOURCE_BASE_API_URL = "https://api.github.com"
GH_TARGET_BASE_API_URL = "https://api.github.com"

# Global token variables
GH_SOURCE_TOKEN = None
GH_TARGET_TOKEN = None

# Constants for API interactions

def log_and_print(message, log_level='info'):
    """Write to log file and print to console with appropriate formatting"""
    RED = '\033[31m'
    GREEN = '\033[32m'
    ORANGE = '\033[38;5;214m'
    RESET = '\033[0m'
    log_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M%S')
    
    # Format the message with timestamp
    formatted_msg = f"{log_datetime}: "
    if log_level == 'error':
        formatted_msg += f"{RED}ERROR: {message}{RESET}"
        logging.error(message)
    elif log_level == 'success':
        formatted_msg += f"{GREEN}SUCCESS: {message}{RESET}"
        logging.info(message)
    elif log_level == 'warning':
        formatted_msg += f"{ORANGE}WARNING: {message}{RESET}"
        logging.warning(message)
    else:
        formatted_msg += f"INFO: {message}"
        logging.info(message)
    
    # Ensure proper line endings and flush output
    sys.stdout.write(formatted_msg + '\n')
    sys.stdout.flush()

def write_migration_summary(output_folder, source_org, target_org, successful_migrations, failed_migrations, migration_details):
    """Write migration status to CSV file with detailed information
    
    Args:
        output_folder: Path to output folder
        source_org: Source organization name
        target_org: Target organization name
        successful_migrations: List of successfully migrated teams
        failed_migrations: List of failed team migrations
        migration_details: Dictionary containing detailed information about each team's migration
    """
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M")
    
    # Create summary file path with org names
    summary_file = os.path.join(output_folder, f"migration_summary_{source_org}_to_{target_org}_{timestamp}.csv")
    
    # Write summary with specified fields
    with open(summary_file, 'w', newline='') as csvfile:
        fieldnames = [
            'team_name',
            'team_status',
            'total_members',
            'members_migrated',
            'members_failed',
            'idp_group_name',
            'idp_mapping_status'
        ]
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()
        
        for team_name, details in migration_details.items():
            writer.writerow({
                'team_name': team_name,
                'team_status': 'success' if team_name in successful_migrations else 'failed',
                'total_members': details.get('total_members', 0),
                'members_migrated': details.get('members_migrated', 0),
                'members_failed': details.get('members_failed', 0),
                'idp_group_name': details.get('idp_group_name', ''),
                'idp_mapping_status': details.get('idp_mapping_status', 'not_attempted')
            })

def handle_rate_limit(gh_client):
    """Handle GitHub API rate limiting with exponential backoff"""
    max_retries = 3
    base_wait_time = 5
    
    for attempt in range(max_retries):
        rate_limit = gh_client.get_rate_limit()
        if rate_limit.core.remaining > 0:
            return False
            
        reset_timestamp = rate_limit.core.reset.timestamp()
        sleep_time = int(reset_timestamp - time.time()) + 1
        log_and_print(f"Rate limit exceeded. Waiting {sleep_time} seconds for reset...", "warning")
        time.sleep(sleep_time)
    
    log_and_print("Maximum rate limit retry attempts exceeded", "error")
    return True



def get_team_members(team):
    """Get all members of a team with their roles"""
    members = []
    rate_limited = True
    max_attempts = 2  # Prevent deep recursion
    attempt = 0
    
    while rate_limited and attempt < max_attempts:
        attempt += 1
        try:
            # Get members with role='member'
            for member in team.get_members(role='member'):
                if hasattr(member, 'login') and member.login:
                    members.append((member.login.strip(), "member"))
                
            # Get maintainers with role='maintainer'
            for member in team.get_members(role='maintainer'):
                if hasattr(member, 'login') and member.login:
                    members.append((member.login.strip(), "maintainer"))
                
            rate_limited = False  # Success, exit the loop
        except RateLimitExceededException:
            log_and_print(f"Rate limit exceeded when getting members for team {team.name}, waiting for reset", "warning")
            handle_rate_limit(team._requester._Requester__connection.rate_limiting)
            # Will retry in the next loop iteration
        except Exception as e:
            log_and_print(f"Error getting members for team {team.name}: {str(e)}", "error")
            return []  # Return empty on other exceptions
    
    return members

def get_team_member_role(team, username):
    """Get the current role of a team member"""
    try:
        membership = team.get_team_membership(username)
        return membership.role if membership else None
    except GithubException:
        return None

def add_team_membership(team, gh_client, username, role):
    """Add a user to a team with the specified role"""
    try:
        # Get the user object
        user = gh_client.get_user(username)
        if not user:
            return False
            
        # The PyGithub library expects 'maintainer' or 'member' as role
        role = role.lower()
        if role not in ['maintainer', 'member']:
            role = 'member'  # Default to member if role is not recognized
            
        team.add_membership(user, role=role)
        return True
    except GithubException as e:
        raise e
    except Exception as e:
        raise e

def validate_user(gh_client, username):
    """Validate that a user exists on GitHub"""
    try:
        user = gh_client.get_user(username.strip())
        return user.login if user else None
    except UnknownObjectException:
        log_and_print(f"User '{username}' not found on GitHub", "warning")
        return None
    except Exception as e:
        log_and_print(f"Error validating user '{username}': {str(e)}", "error")
        return None

def is_org_owner(gh_client, org_name, username):
    """Check if a user is an owner of the organization"""
    rate_limited = True
    max_attempts = 2  # Prevent deep recursion
    attempt = 0
    
    while rate_limited and attempt < max_attempts:
        attempt += 1
        try:
            org = gh_client.get_organization(org_name)
            result = any(member.login == username for member in org.get_members(role='admin'))
            rate_limited = False  # Success, exit the loop
            return result
        except RateLimitExceededException:
            log_and_print(f"Rate limit exceeded when checking if '{username}' is org owner, waiting for reset", "warning")
            handle_rate_limit(gh_client)
            # Will retry in the next loop iteration
        except Exception as e:
            log_and_print(f"Error checking owner status for '{username}': {str(e)}", "error")
            return False
    
    return False  # Return false if we exhausted our attempts

def user_exists_in_org(gh_client, org_name, username):
    """Check if a user exists in the organization"""
    if not username or not username.strip():
        return False
        
    # First validate the user exists on GitHub
    validated_username = validate_user(gh_client, username)
    if not validated_username:
        return False
    
    rate_limited = True
    max_attempts = 2  # Prevent deep recursion
    attempt = 0
    
    while rate_limited and attempt < max_attempts:
        attempt += 1
        try:
            org = gh_client.get_organization(org_name)
            try:
                # Check if user is in the members list
                members = org.get_members()
                result = any(member.login == validated_username for member in members)
                rate_limited = False  # Success, exit the loop
                return result
            except GithubException as e:
                log_and_print(f"Error checking members for '{validated_username}': {str(e)}", "error")
                return False
        except RateLimitExceededException:
            log_and_print(f"Rate limit exceeded when checking if '{username}' is in org, waiting for reset", "warning")
            handle_rate_limit(gh_client)
            # Will retry in the next loop iteration
        except Exception as e:
            log_and_print(f"Error checking user existence for '{username}': {str(e)}", "error")
            return False
    
    return False  # Return false if we exhausted our attempts

def create_or_update_team(gh_target, org_name, team_name, description="", privacy="closed"):
    """Create a new team or get existing team in target organization
    Args:
        gh_target: GitHub instance for target organization
        org_name: Name of target organization
        team_name: Name of team to create/update
        description: Team description
        privacy: Team privacy setting ('secret', 'closed', or 'visible')
    """
    try:
        org = gh_target.get_organization(org_name)
        
        # Check if team exists
        try:
            team = next(team for team in org.get_teams() if team.name == team_name)
            log_and_print(f"Team '{team_name}' already exists in organization '{org_name}' with privacy '{team.privacy}'", "warning")
            
            # Just return existing team
            return team
            
        except StopIteration:
            # Create a new team normally with retry capability
            try:
                team = org.create_team(
                    name=team_name,
                    description=description,
                    privacy=privacy,
                    notification_setting='notifications_enabled'
                )
                log_and_print(f"Created team '{team_name}' in organization '{org_name}' with privacy '{privacy}'", "success")
                return team
            except GithubException as e:
                # Handle specific GitHub exceptions
                if e.status == 422:
                    log_and_print(f"Validation failed while creating team '{team_name}': {str(e)}", "error")
                elif e.status == 403:
                    log_and_print(f"Permission denied while creating team '{team_name}': {str(e)}", "error")
                else:
                    log_and_print(f"GitHub error creating team '{team_name}': {str(e)}", "error")
                raise  # Re-raise to trigger retry
            
    except RateLimitExceededException as e:
        log_and_print(f"Rate limit exceeded while creating team '{team_name}': {str(e)}", "error")
        raise  # Re-raise to trigger retry via decorator
    except Exception as e:
        log_and_print(f"Error creating/updating team '{team_name}' in '{org_name}': {str(e)}", "error")
        raise  # Re-raise to trigger retry via decorator

def set_team_parent(gh_target, org_name, team, parent_team):
    """Set parent team for a team
    Args:
        gh_target: GitHub instance for target organization
        org_name: Name of target organization
        team: Team to set parent for
        parent_team: Parent team
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        # Debug information
        log_and_print(f"Setting parent team - Team: {team.name} (ID: {team.id}), Parent: {parent_team.name} (ID: {parent_team.id})")
        
        # Use the PyGithub library's edit method to set the parent
        team.edit(name=team.name, parent_team_id=parent_team.id)
        log_and_print(f"Successfully set parent team '{parent_team.name}' for team '{team.name}'", "success")
        return True
            
    except Exception as e:
        log_and_print(f"Error setting parent team: {str(e)}", "error")
        return False

def get_team_by_name(gh_target, org_name, team_name):
    """Get team by name from organization
    Args:
        gh_target: GitHub instance for target organization
        org_name: Name of target organization
        team_name: Name of team to find
    Returns:
        Team object if found, None otherwise
    """
    try:
        org = gh_target.get_organization(org_name)
        return next((team for team in org.get_teams() if team.name == team_name), None)
    except Exception as e:
        log_and_print(f"Error getting team '{team_name}': {str(e)}", "error")
        return None

def migrate_team_members(source_team, target_team, gh_target, target_org):
    """Migrate members from source team to target team"""
    users_status = {}
    member_details = []
    members_migrated = 0
    members_failed = 0
    
    try:
        # Get source team members with rate limit handling
        source_members = []
        try:
            source_members = list(source_team.get_members())
        except RateLimitExceededException:
            log_and_print(f"Rate limit exceeded when getting members for team '{source_team.name}'. Waiting for reset...", "warning")
            handle_rate_limit(source_team._requester._Requester__connection.rate_limiting)
            # Try again after waiting
            source_members = list(source_team.get_members())
            
        log_and_print(f"Found {len(source_members)} members in source team '{source_team.name}'")
        
        for index, member in enumerate(source_members, 1):
            log_and_print(f"Processing user '{member.login}' for team '{source_team.name}' ({index}/{len(source_members)})")
            
            try:
                # Check if user exists in target organization
                if not user_exists_in_org(gh_target, target_org, member.login):
                    users_status[member.login] = {
                        'status': 'skipped',
                        'reason': 'User not found in target organization'
                    }
                    members_failed += 1
                    member_details.append(f"{member.login}: Skipped - User not found in target organization")
                    continue
                
                # Get user's role in source team with rate limit handling
                role = None
                try:
                    log_and_print(f"Checking current role for user '{member.login}' in team '{source_team.name}'")
                    role = 'maintainer' if source_team.get_team_membership(member).role == 'maintainer' else 'member'
                except RateLimitExceededException:
                    log_and_print(f"Rate limit exceeded when checking role for '{member.login}'. Waiting for reset...", "warning")
                    handle_rate_limit(source_team._requester._Requester__connection.rate_limiting)
                    # Try again after waiting
                    role = 'maintainer' if source_team.get_team_membership(member).role == 'maintainer' else 'member'
                
                # Add user to target team with appropriate role
                log_and_print(f"Adding/Updating user '{member.login}' with role '{role}' to team '{source_team.name}'")
                try:
                    target_team.add_membership(member, role=role)
                except RateLimitExceededException:
                    log_and_print(f"Rate limit exceeded when adding '{member.login}'. Waiting for reset...", "warning")
                    handle_rate_limit(target_team._requester._Requester__connection.rate_limiting)
                    # Try again after waiting
                    target_team.add_membership(member, role=role)
                
                users_status[member.login] = {
                    'status': 'success',
                    'role': role
                }
                members_migrated += 1
                member_details.append(f"{member.login}: Success - Added as {role}")
                log_and_print(f"Successfully added {member.login} as {role} to team '{source_team.name}'", "success")
                
            except RateLimitExceededException as e:
                log_and_print(f"Rate limit exceeded when processing '{member.login}'. This user will be skipped.", "error")
                users_status[member.login] = {
                    'status': 'failed',
                    'error': f"Rate limit exceeded: {str(e)}"
                }
                members_failed += 1
                member_details.append(f"{member.login}: Failed - Rate limit exceeded")
            except Exception as e:
                users_status[member.login] = {
                    'status': 'failed',
                    'error': str(e)
                }
                members_failed += 1
                member_details.append(f"{member.login}: Failed - {str(e)}")
                log_and_print(f"Error adding user '{member.login}' to team '{source_team.name}': {str(e)}", "error")
        
        return {
            'success': members_failed == 0,
            'total_members': len(source_members),
            'members_migrated': members_migrated,
            'members_failed': members_failed,
            'member_details': member_details
        }
            
    except RateLimitExceededException as e:
        error_msg = f"Rate limit exceeded during team member migration: {str(e)}"
        log_and_print(error_msg, "error")
        return {
            'success': False,
            'total_members': 0,
            'members_migrated': members_migrated,
            'members_failed': members_failed,
            'member_details': member_details + [f"Error: Rate limit exceeded"]
        }
    except Exception as e:
        error_msg = f"Error migrating members for team '{source_team.name}': {str(e)} \nError type: {type(e)} \nError details: {str(e)}"
        log_and_print(error_msg, "error")
        return {
            'success': False,
            'total_members': 0,
            'members_migrated': members_migrated,
            'members_failed': members_failed,
            'member_details': member_details + [f"Error: {str(e)}"]
        }

def check_external_idp_group_exists(org_name, idp_group_name, token, display_name=None):
    """Check if an external IDP group with the given name exists
    
    Args:
        org_name: Name of the organization
        idp_group_name: Name of the IDP group to check
        token: GitHub token
        display_name: Optional display name to check (defaults to idp_group_name)
    
    Returns:
        bool: True if the group exists, False otherwise
    """
    headers = {
        'Accept': 'application/vnd.github.v3+json',
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json'
    }
    
    # If display_name is not provided, use the idp_group_name
    search_name = display_name or idp_group_name
    
    # Build URL to search for external groups
    url = f"{GH_TARGET_BASE_API_URL}/orgs/{org_name}/external-groups?display_name={search_name}"
    
    try:
        log_and_print(f"Checking if external IDP group '{search_name}' exists in organization '{org_name}'")
        response = requests.get(url, headers=headers, verify=False)
        
        if response.status_code == 200:
            groups = response.json().get('groups', [])
            
            # Check if any group matches the search name
            matching_groups = [
                group for group in groups 
                if group['group_name'].lower() == search_name.lower() or 
                   search_name.lower() in group['group_name'].lower()
            ]
            
            if matching_groups:
                group_name = matching_groups[0]['group_name']
                log_and_print(f"Found matching external IDP group: '{group_name}'", "success")
                return True
            else:
                log_and_print(f"No matching external IDP group found for '{search_name}'", "warning")
                return False
        else:
            log_and_print(f"Failed to check external IDP groups: {response.status_code} - {response.text}", "error")
            return False
    except Exception as e:
        log_and_print(f"Error checking external IDP group: {str(e)}", "error")
        return False

def migrate_teams(gh_source, gh_target, source_org, target_org, output_folder, teams_to_migrate=None, migrate_users=False, map_idp_groups=False, migrate_parent_child=False):
    """Migrate teams from source to target organization"""
    try:
        source_org_obj = gh_source.get_organization(source_org)
        migration_status = {}
        migration_details = {}
        
        # Add progress tracking
        total_teams = len(teams_to_migrate) if teams_to_migrate else len(list(source_org_obj.get_teams()))
        current_team = 0
        
        if not teams_to_migrate:
            teams_to_migrate = [team.slug for team in source_org_obj.get_teams()]
        
        # First pass: Create all teams
        for team_name in teams_to_migrate:
            try:
                source_team = source_org_obj.get_team_by_slug(team_name)
                log_and_print(f"Processing team: {team_name}")
                
                # Initialize team details
                team_details = {
                    'description': source_team.description or '',
                    'privacy': source_team.privacy,
                    'total_members': 0,
                    'members_migrated': 0,
                    'members_failed': 0,
                    'member_details': [],
                    'idp_group_name': team_name,
                    'idp_mapping_status': 'not_attempted'
                }
                
                # Check if idp group exists before proceeding with team creation
                idp_group_exists = False
                if map_idp_groups:
                    log_and_print(f"Checking if idp group name '{team_name}' exists in the org '{target_org}'")
                    idp_group_exists = check_external_idp_group_exists(target_org, team_name, GH_TARGET_TOKEN, team_name)
                    
                    if not idp_group_exists:
                        log_and_print(f"IDP group '{team_name}' does not exist in organization '{target_org}'. Skipping team creation.", "warning")
                        migration_status[team_name] = "skipped"
                        team_details['idp_mapping_status'] = 'group_not_found'
                        migration_details[team_name] = team_details
                        continue

                # Create or update team in target organization
                target_team = create_or_update_team(
                    gh_target,
                    target_org,
                    team_name,
                    source_team.description or "",
                    source_team.privacy
                )
                
                if target_team:
                    # Update IDP mapping status
                    # If map_idp_groups is true
                    if map_idp_groups:
                        try:
                            # # Step 1: Check if team is already mapped to the expected group
                            # log_and_print(f"IDP groups mapping enabled: Checking if team '{team_name}' is already mapped to the expected group")
                            # is_mapped, existing_mapping = check_team_external_group_mapping(target_org, team_name, GH_TARGET_TOKEN, team_name)
                            
                            # if is_mapped:
                            #     log_and_print(f"Team '{team_name}' is already correctly mapped to the expected external group. Skipping member removal and remapping.", "success")
                            #     team_details['idp_mapping_status'] = 'success'
                            #     continue
                                
                            # Step 2: Remove all existing members from the target team
                            log_and_print(f"IDP group exist for mapping: Removing all existing members from target team '{team_name}'")
                            
                            # Get all members from the target team
                            target_members = list(target_team.get_members())
                            if target_members:
                                member_usernames = [member.login for member in target_members]
                                
                                # Remove all members from the target team
                                success_count, failed_count, details = remove_users_from_team(
                                    target_org, team_name, GH_TARGET_TOKEN, member_usernames)
                                
                                log_and_print(f"Removed {success_count} members from team '{team_name}', {failed_count} failed")
                                if failed_count > 0:
                                    log_and_print(f"Failed to remove some members from team '{team_name}'.", "warning")
                            else:
                                log_and_print(f"No existing members found in target team '{team_name}'")
                            
                            # Map the team to IDP group by name
                            log_and_print(f"Mapping team '{team_name}' to IDP group with matching name")
                            if map_external_group_to_team(target_org, team_name, GH_TARGET_TOKEN):
                                team_details['idp_mapping_status'] = 'success'
                                log_and_print(f"Successfully mapped team '{team_name}' to IDP group")
                            else:
                                team_details['idp_mapping_status'] = 'failed'
                                log_and_print(f"Failed to map team '{team_name}' to IDP group")
                        except Exception as e:
                            log_and_print(f"Error setting up IDP mapping for team '{team_name}': {str(e)}", "error")
                            team_details['idp_mapping_status'] = 'failed'
                    
                    # Migrate team members if flag is set and IDP groups are not mapped
                    # (since IDP will handle membership if mapping is enabled)
                    if migrate_users and not map_idp_groups:
                        # Proceed with member migration
                        member_results = migrate_team_members(source_team, target_team, gh_target, target_org)
                        migration_status[team_name] = "success" if member_results['success'] else "partial_success"
                        
                        # Update team details with member migration results
                        team_details.update({
                            'total_members': member_results['total_members'],
                            'members_migrated': member_results['members_migrated'],
                            'members_failed': member_results['members_failed'],
                            'member_details': member_results['member_details']
                        })
                    else:
                        migration_status[team_name] = "success"
                        log_and_print(f"Skipping user migration for team '{team_name}' (--migrate-users not specified)")
                else:
                    migration_status[team_name] = "failed"
                    if map_idp_groups:
                        team_details['idp_mapping_status'] = 'failed'
                
                migration_details[team_name] = team_details
                    
            except Exception as e:
                log_and_print(f"Error processing team '{team_name}': {str(e)}", "error")
                migration_status[team_name] = "failed"
                migration_details[team_name] = {
                    'description': '',
                    'privacy': '',
                    'total_members': 0,
                    'members_migrated': 0,
                    'members_failed': 0,
                    'member_details': [f"Error: {str(e)}"],
                    'idp_group_name': team_name,
                    'idp_mapping_status': 'failed' if map_idp_groups else 'not_attempted'
                }
        
        # Second pass: Set up parent-child relationships
        if migrate_parent_child:
            log_and_print("Setting up parent-child relationships")
            for team_name in teams_to_migrate:
                try:
                    source_team = source_org_obj.get_team_by_slug(team_name)
                    target_team = get_team_by_name(gh_target, target_org, team_name)
                    
                    # Get parent team from source
                    parent = source_team.parent
                    if parent:
                        parent_name = parent.slug
                        
                        # Find parent team in target org
                        target_parent = get_team_by_name(gh_target, target_org, parent_name)
                        if target_parent:
                            log_and_print(f"Setting parent team '{target_parent.name}' for team '{target_team.name}'")
                            set_team_parent(gh_target, target_org, target_team, target_parent)
                        else:
                            log_and_print(f"Parent team '{parent_name}' not found in target organization", "warning")
                
                except Exception as e:
                    log_and_print(f"Error processing parent team for '{team_name}': {str(e)}", "error")
                    continue
        else:
            log_and_print("Skipping parent-child relationship migration (--migrate-parent-child not specified)")
        
        successful_migrations = [team for team, status in migration_status.items() if status == "success"]
        failed_migrations = [team for team, status in migration_status.items() if status != "success"]
        
        write_migration_summary(
            output_folder,
            source_org,
            target_org,
            successful_migrations,
            failed_migrations,
            migration_details
        )
        
        return all(status == "success" for status in migration_status.values())
            
    except RateLimitExceededException as e:
        log_and_print(f"Rate limit exceeded during team migration: {str(e)}", "error")
        log_and_print("Waiting for rate limit reset before continuing...")
        # Wait for rate limit reset
        handle_rate_limit(gh_source)
        # Continue from where we left off
        return migrate_teams(gh_source, gh_target, source_org, target_org, output_folder, teams_to_migrate, migrate_users, map_idp_groups, migrate_parent_child)
    except Exception as e:
        log_and_print(f"Error during team migration: {str(e)}", "error")
        return {}

def setup_logging(output_folder):
    """Setup logging"""
    # Create the output directory if it doesn't exist
    os.makedirs(output_folder, exist_ok=True)
    
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')
    log_file_path = os.path.join(output_folder, f"TEAM_MIGRATION_LOG_{current_datetime}.log")
    
    logging.basicConfig(
        filename=log_file_path,
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )

def parse_args():
    """Parse command line arguments"""
    parser = argparse.ArgumentParser(description='Migrate GitHub teams between organizations')
    parser.add_argument('-so', '--source_org', required=True, help='Source GitHub organization name')
    parser.add_argument('-to', '--target_org', required=True, help='Target GitHub organization name')
    parser.add_argument('-st', '--source_token_env', required=True, help='Environment variable containing source GitHub token')
    parser.add_argument('-dt', '--target_token_env', required=True, help='Environment variable containing target GitHub token')
    parser.add_argument('-sc', '--source_cert_path', help='Path to source organization certificate')
    parser.add_argument('-tc', '--target_cert_path', help='Path to target organization certificate')
    parser.add_argument('-t', '--teams', help='Comma-separated list of teams to migrate (optional)')
    parser.add_argument('-o', '--output_folder', default='./output', help='Output folder for logs and summaries')
    parser.add_argument('--migrate-users', action='store_true', help='Migrate team members (default: False)')
    parser.add_argument('--map-idp-groups', action='store_true', help='Map teams to IDP groups (default: False, when enabled will automatically remove existing members since IDP will manage membership)')
    parser.add_argument('--migrate-parent-child', action='store_true', help='Migrate parent-child relationships between teams (default: False)')
    
    return parser.parse_args()

def create_team_direct(org_name, token, team_name, description="", privacy="closed"):
    """Create a new team in the specified organization using direct API call
    
    Args:
        org_name: Name of the organization
        token: GitHub token
        team_name: Name of the team to create
        description: Team description
        privacy: Team privacy setting ('secret', 'closed', or 'visible')
    
    Returns:
        dict: Team data if successful, None otherwise
    """
    headers = {
        'Accept': 'application/vnd.github.v3+json',
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json'
    }
    
    create_url = f"{GH_TARGET_BASE_API_URL}/orgs/{org_name}/teams"
    data = {
        'name': team_name,
        'description': description,
        'privacy': privacy,
        'notification_setting': 'notifications_enabled'
    }
    
    try:
        log_and_print(f"Creating team '{team_name}' in organization '{org_name}'")
        response = requests.post(create_url, headers=headers, json=data, verify=False)
        
        if response.status_code == 201:
            team_data = response.json()
            log_and_print(f"Successfully created team '{team_name}' with ID {team_data.get('id')}", "success")
            return team_data
        else:
            log_and_print(f"Failed to create team: {response.status_code} - {response.text}", "error")
            return None
    except Exception as e:
        log_and_print(f"Error creating team: {str(e)}", "error")
        return None

def remove_users_from_team(org_name, team_slug, token, users):
    """Remove users from a team
    
    Args:
        org_name: Name of the organization
        team_slug: Slug of the team
        token: GitHub token
        users: List of usernames to remove
    
    Returns:
        tuple: (success_count, failed_count, details)
    """
    headers = {
        'Accept': 'application/vnd.github.v3+json',
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json'
    }
    
    success_count = 0
    failed_count = 0
    details = []
    
    # Break users into batches to avoid overwhelming API
    batch_size = 10
    user_batches = [users[i:i + batch_size] for i in range(0, len(users), batch_size)]
    
    for batch in user_batches:
        for username in batch:
            username = username.strip()
            if not username:
                continue
                
            remove_url = f"{GH_TARGET_BASE_API_URL}/orgs/{org_name}/teams/{team_slug}/memberships/{username}"
            
            try:
                log_and_print(f"Removing user '{username}' from team '{team_slug}'")
                response = requests.delete(remove_url, headers=headers, verify=False)
                
                if response.status_code in [204, 404]:  # 204: Success, 404: User not in team
                    success_count += 1
                    details.append(f"{username}: Success - Removed from team")
                    log_and_print(f"Successfully removed user '{username}' from team '{team_slug}'", "success")
                elif response.status_code == 403:
                    # Permission denied - log but don't retry
                    failed_count += 1
                    details.append(f"{username}: Failed - Permission denied - {response.text}")
                    log_and_print(f"Permission denied removing user '{username}': {response.text}", "error")
                elif response.status_code >= 500:
                    # Server error - raise to trigger retry
                    details.append(f"{username}: Failed (will retry) - {response.status_code} - {response.text}")
                    log_and_print(f"Server error removing user '{username}' (will retry): {response.status_code}", "warning")
                    response.raise_for_status()
                else:
                    failed_count += 1
                    details.append(f"{username}: Failed - {response.status_code} - {response.text}")
                    log_and_print(f"Failed to remove user '{username}': {response.status_code} - {response.text}", "error")
            except requests.exceptions.RequestException as e:
                # For network or GitHub API exceptions, allow retry mechanism to work
                log_and_print(f"Network error removing user '{username}' (will retry): {str(e)}", "warning")
                raise
            except Exception as e:
                failed_count += 1
                details.append(f"{username}: Failed - {str(e)}")
                log_and_print(f"Error removing user '{username}': {str(e)}", "error")
        
        # Small delay between batches to avoid rate limiting
        if len(user_batches) > 1 and batch != user_batches[-1]:
            time.sleep(1)
    
    return success_count, failed_count, details

def get_external_group_id(org_name, token, group_id):
    """Get external group details using the group ID
    
    Args:
        org_name: Name of the organization
        token: GitHub token
        group_id: External group ID
    
    Returns:
        dict: Group details if successful, None otherwise
    """
    headers = {
        'Accept': 'application/vnd.github.v3+json',
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json'
    }
    
    url = f"{GH_SOURCE_BASE_API_URL}/orgs/{org_name}/external-groups/{group_id}"
    
    try:
        log_and_print(f"Fetching external group with ID '{group_id}' for organization '{org_name}'")
        response = requests.get(url, headers=headers, verify=False)
        
        if response.status_code == 200:
            group_data = response.json()
            log_and_print(f"Successfully retrieved external group '{group_data.get('group_name')}'", "success")
            return group_data
        else:
            log_and_print(f"Failed to get external group: {response.status_code} - {response.text}", "error")
            return None
    except Exception as e:
        log_and_print(f"Error getting external group: {str(e)}", "error")
        return None

def map_external_group_to_team(org_name, team_slug, token, group_id=None):
    """Map an external group to a GitHub team
    Args:
        org_name: Name of the organization
        team_slug: Slug of the team
        token: GitHub token
        group_id: External group ID (optional, if None will look up by team name)
    Returns:
        bool: True if successful, False otherwise
    """
    try:
        headers = {
            'Accept': 'application/vnd.github.v3+json',
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json'
        }
        
        # First check if the team is already mapped to the expected group
        is_mapped, existing_mapping = check_team_external_group_mapping(org_name, team_slug, token, team_slug)
        if is_mapped:
            log_and_print(f"Team '{team_slug}' is already correctly mapped to external group. No changes needed.", "success")
            return True
        
        # If group_id not provided, look it up using team name
        if not group_id:
            log_and_print(f"Looking up external group ID for team '{team_slug}'")
            external_groups_url = f"{GH_TARGET_BASE_API_URL}/orgs/{org_name}/external-groups?display_name={team_slug}"
            response = requests.get(external_groups_url, headers=headers, verify=False)
            
            if response.status_code != 200:
                log_and_print(f"Failed to get external groups by display name: {response.status_code} - {response.text}", "error")
                return False
                
            groups = response.json().get('groups', [])
            if not groups:
                log_and_print(f"No external group found matching team name '{team_slug}'", "warning")
                return False
                
            # Find the best matching group by name
            matching_group = next((g for g in groups if g['group_name'].lower() == team_slug.lower()), None)
            
            if not matching_group:
                log_and_print(f"No matching external group found for team '{team_slug}'", "warning")
                return False
                
            group_id = matching_group['group_id']
            group_name = matching_group['group_name']
            log_and_print(f"Found matching external group '{group_name}' with ID '{group_id}'", "success")
        else:
            # Verify the group exists if ID was provided
            group_data = get_external_group_id(org_name, token, group_id)
            if not group_data:
                log_and_print(f"Cannot map team to non-existent group ID '{group_id}'", "error")
                return False
            group_name = group_data.get('group_name', 'Unknown Group')
        
        # Map team to external group
        url = f"{GH_TARGET_BASE_API_URL}/orgs/{org_name}/teams/{team_slug}/external-groups"
        data = {
            'group_id': group_id
        }
        
        log_and_print(f"Mapping team '{team_slug}' to external group '{group_name}' with ID '{group_id}'")
        response = requests.patch(url, headers=headers, json=data, verify=False)
        
        if response.status_code in [200, 201]:
            log_and_print(f"Successfully mapped team '{team_slug}' to external group '{group_name}'", "success")
            return True
        elif response.status_code == 404:
            log_and_print(f"Team '{team_slug}' or external group not found: {response.text}", "error")
            return False
        elif response.status_code == 422:
            log_and_print(f"Validation failed for team '{team_slug}' mapping: {response.text}", "error")
            return False
        elif response.status_code == 403:
            log_and_print(f"Permission denied for mapping team '{team_slug}' to external group: {response.text}", "error")
            return False
        else:
            log_and_print(f"Failed to map team to external group: {response.status_code} - {response.text}", "error")
            # For server errors (500s) or network issues, raise the exception to trigger retry
            response.raise_for_status()
            return False
    except requests.exceptions.RequestException as e:
        log_and_print(f"Network error mapping team to external group: {str(e)}", "error")
        raise  # Raise to trigger retry
    except Exception as e:
        log_and_print(f"Error mapping team to external group: {str(e)}", "error")
        raise  # Raise to trigger retry

def check_team_external_group_mapping(org_name, team_slug, token, expected_group_name=None):
    """Check if a team is already mapped to an external group
    
    Args:
        org_name: Name of the organization
        team_slug: Slug of the team
        token: GitHub token
        expected_group_name: Name of the external group to check for (optional)
        
    Returns:
        tuple: (is_mapped, group_data) where:
            - is_mapped is a boolean indicating if the team is mapped to the expected group
            - group_data is a dict with details about the current mapping (or None if no mapping)
    """
    headers = {
        'Accept': 'application/vnd.github.v3+json',
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json'
    }
    
    url = f"{GH_TARGET_BASE_API_URL}/orgs/{org_name}/teams/{team_slug}/external-groups"
    
    try:
        log_and_print(f"Checking if team '{team_slug}' is already mapped to an external group")
        response = requests.get(url, headers=headers, verify=False)
        
        if response.status_code == 200:
            mapping_data = response.json()
            
            # Check if there's an existing mapping
            if mapping_data and 'groups' in mapping_data and mapping_data['groups']:
                group_data = mapping_data['groups'][0]  # Get the first (and typically only) mapping
                group_name = group_data.get('group_name')
                group_id = group_data.get('group_id')
                
                log_and_print(f"Team '{team_slug}' is currently mapped to external group '{group_name}'")
                
                # If expected_group_name is provided, check if it matches
                if expected_group_name:
                    is_expected_group = (group_name.lower() == expected_group_name.lower() or 
                                        expected_group_name.lower() in group_name.lower())
                    
                    if is_expected_group:
                        log_and_print(f"Team '{team_slug}' is already mapped to the expected group '{group_name}'")
                        return True, group_data
                    else:
                        log_and_print(f"Team '{team_slug}' is mapped to group '{group_name}' but expected '{expected_group_name}'")
                        return False, group_data
                else:
                    # If no expected name provided, just return that it's mapped
                    return True, group_data
            else:
                log_and_print(f"Team '{team_slug}' is not mapped to any external group")
                return False, None
        elif response.status_code == 404:
            log_and_print(f"Team '{team_slug}' not found or has no external group mapping")
            return False, None
        else:
            log_and_print(f"Error checking team external group mapping: {response.status_code} - {response.text}", "error")
            return False, None
    except Exception as e:
        log_and_print(f"Error checking team external group mapping: {str(e)}", "error")
        return False, None

def main():
    """Main function"""
    args = parse_args()
    
    setup_logging(args.output_folder)
    
    # Get GitHub tokens and set globals
    global GH_SOURCE_TOKEN, GH_TARGET_TOKEN
    
    GH_SOURCE_TOKEN = os.getenv(args.source_token_env)
    if not GH_SOURCE_TOKEN:
        raise ValueError(f"Environment variable '{args.source_token_env}' not set or empty")
    
    GH_TARGET_TOKEN = os.getenv(args.target_token_env)
    if not GH_TARGET_TOKEN:
        raise ValueError(f"Environment variable '{args.target_token_env}' not set or empty")
    
    try:
        # Configure SSL verification
        source_verify = args.source_cert_path if args.source_cert_path else True
        target_verify = args.target_cert_path if args.target_cert_path else True
        
        # Suppress SSL warnings if using custom certificates
        if args.source_cert_path or args.target_cert_path:
            import urllib3
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        

        
        gh_source = Github(
            auth=Auth.Token(GH_SOURCE_TOKEN),
            verify=source_verify,
            base_url=GH_SOURCE_BASE_API_URL
        )
        gh_target = Github(
            auth=Auth.Token(GH_TARGET_TOKEN),
            verify=target_verify,
            base_url=GH_TARGET_BASE_API_URL
        )
        
        # Parse teams list if provided
        teams_to_migrate = [t.strip() for t in args.teams.split(',')] if args.teams else None
        
        # Start migration
        migrate_teams(
            gh_source,
            gh_target,
            args.source_org,
            args.target_org,
            args.output_folder,
            teams_to_migrate,
            args.migrate_users,
            args.map_idp_groups,
            args.migrate_parent_child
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
