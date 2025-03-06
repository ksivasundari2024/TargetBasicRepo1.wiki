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
    """Handle GitHub API rate limiting"""
    rate_limit = gh_client.get_rate_limit()
    if rate_limit.core.remaining == 0:
        reset_timestamp = rate_limit.core.reset.timestamp()
        sleep_time = int(reset_timestamp - time.time()) + 1
        log_and_print(f"Rate limit exceeded. Waiting {sleep_time} seconds for reset...", "warning")
        time.sleep(sleep_time)
        return True
    return False

def get_team_members(team):
    """Get all members of a team with their roles"""
    members = []
    try:
        # Get members with role='member'
        for member in team.get_members(role='member'):
            if hasattr(member, 'login') and member.login:
                members.append((member.login.strip(), "member"))
            
        # Get maintainers with role='maintainer'
        for member in team.get_members(role='maintainer'):
            if hasattr(member, 'login') and member.login:
                members.append((member.login.strip(), "maintainer"))
            
        return members
    except RateLimitExceededException:
        handle_rate_limit(team._requester._Requester__connection.rate_limiting)
        return get_team_members(team)  # Retry after rate limit reset
    except Exception as e:
        log_and_print(f"Error getting members for team {team.name}: {str(e)}", "error")
        return []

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
    try:
        org = gh_client.get_organization(org_name)
        return any(member.login == username for member in org.get_members(role='admin'))
    except RateLimitExceededException:
        handle_rate_limit(gh_client)
        return is_org_owner(gh_client, org_name, username)  # Retry after rate limit reset
    except Exception as e:
        log_and_print(f"Error checking owner status for '{username}': {str(e)}", "error")
        return False

def user_exists_in_org(gh_client, org_name, username):
    """Check if a user exists in the organization"""
    try:
        if not username or not username.strip():
            return False
            
        # First validate the user exists on GitHub
        validated_username = validate_user(gh_client, username)
        if not validated_username:
            return False
            
        org = gh_client.get_organization(org_name)
        try:
            # Check if user is in the members list
            members = org.get_members()
            return any(member.login == validated_username for member in members)
        except GithubException as e:
            log_and_print(f"Error checking members for '{validated_username}': {str(e)}", "error")
            return False
            
    except RateLimitExceededException:
        handle_rate_limit(gh_client)
        return user_exists_in_org(gh_client, org_name, username)  # Retry after rate limit reset
    except Exception as e:
        log_and_print(f"Error checking user existence for '{username}': {str(e)}", "error")
        return False

def check_team_sync_enabled(org_name, token):
    """Check if team synchronization is enabled for the organization
    Args:
        org_name: Name of the organization
        token: GitHub token
    Returns:
        bool: True if team sync is enabled, False otherwise
    """
    import requests
    
    headers = {
        'Accept': 'application/vnd.github.v3+json',
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json'
    }
    
    url = f'https://api.github.com/orgs/{org_name}/team-sync/groups'
    try:
        response = requests.get(url, headers=headers, verify=False)
        return response.status_code == 200
    except:
        return False

def create_team_with_idp_mapping(org_name, team_name, token, description="", privacy="closed"):
    """Create a team and set IDP mapping in a single API call if team sync is enabled
    Args:
        org_name: Name of the organization
        team_name: Name of the team
        token: GitHub token
        description: Team description
        privacy: Team privacy setting ('secret', 'closed', or 'visible')
    Returns:
        True if successful, False otherwise
    """
    import requests
    
    # First check if team sync is enabled
    if not check_team_sync_enabled(org_name, token):
        log_and_print("Team synchronization is not enabled for this organization. Creating team without IDP mapping.", "warning")
        headers = {
            'Accept': 'application/vnd.github.v3+json',
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json'
        }
        
        # Create team without IDP mapping
        create_url = f'https://api.github.com/orgs/{org_name}/teams'
        data = {
            'name': team_name,
            'description': description,
            'privacy': privacy,
            'notification_setting': 'notifications_enabled'
        }
        
        try:
            response = requests.post(create_url, headers=headers, json=data, verify=False)
            if response.status_code == 201:
                log_and_print(f"Successfully created team '{team_name}' (without IDP mapping)", "success")
                return True
            else:
                log_and_print(f"Failed to create team: {response.status_code} - {response.text}", "error")
                return False
        except Exception as e:
            log_and_print(f"Error creating team: {str(e)}", "error")
            return False
    
    # If team sync is enabled, proceed with IDP mapping
    headers = {
        'Accept': 'application/vnd.github.v3+json',
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json'
    }
    
    # Get available IDP groups
    groups_url = f'https://api.github.com/orgs/{org_name}/team-sync/groups'
    log_and_print(f"Fetching IDP groups for organization '{org_name}'")
    
    try:
        response = requests.get(groups_url, headers=headers, verify=False)
        if response.status_code != 200:
            log_and_print(f"Failed to get IDP groups: {response.status_code} - {response.text}", "error")
            return False
            
        groups = response.json().get('groups', [])
        if not groups:
            log_and_print(f"No IDP groups found for organization '{org_name}'. Creating team without IDP mapping.", "warning")
            return create_team_with_idp_mapping(org_name, team_name, token, description, privacy)
            
        # Find matching IDP group
        matching_group = None
        for group in groups:
            if group['group_name'].lower() == team_name.lower():
                matching_group = group
                break
                
        if not matching_group:
            log_and_print(f"No matching IDP group found for team '{team_name}'. Creating team without IDP mapping.", "warning")
            return create_team_with_idp_mapping(org_name, team_name, token, description, privacy)
        
        # Create team with IDP mapping in a single call
        create_url = f'https://api.github.com/orgs/{org_name}/teams'
        data = {
            'name': team_name,
            'description': description,
            'privacy': privacy,
            'notification_setting': 'notifications_enabled',
            'idp_group_mapping': {
                'groups': [matching_group['group_name']],
                'group_id': matching_group['group_id'],
                'sync_group_attributes': True
            }
        }
        
        log_and_print(f"Creating team '{team_name}' with IDP mapping to group '{matching_group['group_name']}'")
        response = requests.post(create_url, headers=headers, json=data, verify=False)
        
        if response.status_code == 201:
            log_and_print(f"Successfully created team '{team_name}' with IDP mapping", "success")
            return True
        else:
            log_and_print(f"Failed to create team with IDP mapping: {response.status_code} - {response.text}", "error")
            return False
            
    except Exception as e:
        log_and_print(f"Error creating team with IDP mapping: {str(e)}", "error")
        return False

def create_or_update_team(gh_target, org_name, team_name, description="", privacy="closed", map_idp_groups=False):
    """Create a new team or get existing team in target organization
    Args:
        gh_target: GitHub instance for target organization
        org_name: Name of target organization
        team_name: Name of team to create/update
        description: Team description
        privacy: Team privacy setting ('secret', 'closed', or 'visible')
        map_idp_groups: Whether to map IDP groups
    """
    try:
        org = gh_target.get_organization(org_name)
        
        # Check if team exists
        try:
            team = next(team for team in org.get_teams() if team.name == team_name)
            log_and_print(f"Team '{team_name}' already exists in organization '{org_name}' with privacy '{team.privacy}'", "warning")
            
            # For existing teams, update IDP mapping if requested
            if map_idp_groups:
                # First check if team sync is enabled
                if not check_team_sync_enabled(org_name, os.getenv("GH_TARGET_TOKEN")):
                    log_and_print("Team synchronization is not enabled for this organization. Skipping IDP mapping.", "warning")
                    return team
                
                # Get available IDP groups
                groups_url = f'https://api.github.com/orgs/{org_name}/team-sync/groups'
                log_and_print(f"Fetching IDP groups for organization '{org_name}'")
                
                try:
                    response = requests.get(groups_url, headers={
                        'Accept': 'application/vnd.github.v3+json',
                        'Authorization': f'Bearer {os.getenv("GH_TARGET_TOKEN")}',
                        'Content-Type': 'application/json'
                    }, verify=False)
                    if response.status_code != 200:
                        log_and_print(f"Failed to get IDP groups: {response.status_code} - {response.text}", "error")
                        return team
                        
                    groups = response.json().get('groups', [])
                    if not groups:
                        log_and_print(f"No IDP groups found for organization '{org_name}'", "warning")
                        return team
                        
                    # Find matching IDP group
                    matching_group = None
                    for group in groups:
                        if group['group_name'].lower() == team_name.lower():
                            matching_group = group
                            break
                            
                    if not matching_group:
                        log_and_print(f"No matching IDP group found for team '{team_name}'", "warning")
                        return team
                    
                    # Remove existing members if any
                    members = list(team.get_members())
                    if members:
                        log_and_print(f"Removing {len(members)} members from team '{team_name}' before setting IDP mapping")
                        for member in members:
                            try:
                                team.remove_membership(member)
                                log_and_print(f"Removed member '{member.login}' from team '{team_name}'")
                            except Exception as e:
                                log_and_print(f"Error removing member '{member.login}' from team: {str(e)}", "error")
                                return None
                        
                        # Wait a moment for member removal to take effect
                        time.sleep(2)
                    
                    # Update IDP mapping
                    data = {
                        'idp_group_mapping': {
                            'groups': [matching_group['group_name']],
                            'group_id': matching_group['group_id'],
                            'sync_group_attributes': True
                        }
                    }
                    
                    url = f'https://api.github.com/orgs/{org_name}/teams/{team.slug}'
                    log_and_print(f"Setting IDP mapping for team '{team_name}' using group '{matching_group['group_name']}'")
                    response = requests.patch(url, headers={
                        'Accept': 'application/vnd.github.v3+json',
                        'Authorization': f'Bearer {os.getenv("GH_TARGET_TOKEN")}',
                        'Content-Type': 'application/json'
                    }, json=data, verify=False)
                    
                    if response.status_code == 200:
                        log_and_print(f"Successfully set IDP mapping for team '{team_name}' to group '{matching_group['group_name']}'", "success")
                    else:
                        log_and_print(f"Failed to set IDP mapping for team '{team_name}': {response.status_code} - {response.text}", "error")
                        return None
                
                except Exception as e:
                    log_and_print(f"Error setting IDP mapping for team '{team_name}': {str(e)}", "error")
                    return None
            
            return team
            
        except StopIteration:
            # For new teams, create with IDP mapping in one call if requested
            if map_idp_groups:
                if create_team_with_idp_mapping(org_name, team_name, os.getenv("GH_TARGET_TOKEN"), description, privacy):
                    return gh_target.get_organization(org_name).get_team_by_slug(team_name)
            
            # If not mapping IDP or if the combined creation failed, create normally
            team = org.create_team(
                name=team_name,
                description=description,
                privacy=privacy,
                notification_setting='notifications_enabled'
            )
            log_and_print(f"Created team '{team_name}' in organization '{org_name}' with privacy '{privacy}'", "success")
            return team
            
    except Exception as e:
        log_and_print(f"Error creating/updating team '{team_name}' in '{org_name}': {str(e)}", "error")
        return None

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
    try:
        users_status = {}
        member_details = []
        members_migrated = 0
        members_failed = 0
        
        # Get source team members
        source_members = list(source_team.get_members())
        log_and_print(f"Found {len(source_members)} members in source team '{source_team.name}'")
        
        for member in source_members:
            log_and_print(f"Processing user '{member.login}' for team '{source_team.name}'")
            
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
                
                # Get user's role in source team
                log_and_print(f"Checking current role for user '{member.login}' in team '{source_team.name}'")
                role = 'maintainer' if source_team.get_team_membership(member).role == 'maintainer' else 'member'
                
                # Add user to target team with appropriate role
                log_and_print(f"Adding/Updating user '{member.login}' with role '{role}' to team '{source_team.name}'")
                target_team.add_membership(member, role=role)
                
                users_status[member.login] = {
                    'status': 'success',
                    'role': role
                }
                members_migrated += 1
                member_details.append(f"{member.login}: Success - Added as {role}")
                log_and_print(f"Successfully added {member.login} as {role} to team '{source_team.name}'", "success")
                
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
            
    except Exception as e:
        error_msg = f"Error migrating members for team '{source_team.name}': {str(e)} \nError type: {type(e)} \nError details: {str(e)}"
        log_and_print(error_msg, "error")
        return {
            'success': False,
            'total_members': 0,
            'members_migrated': 0,
            'members_failed': 0,
            'member_details': [f"Error: {str(e)}"]
        }

def migrate_teams(gh_source, gh_target, source_org, target_org, output_folder, teams_to_migrate=None, migrate_users=False, map_idp_groups=False, migrate_parent_child=False):
    """Migrate teams from source to target organization"""
    try:
        source_org_obj = gh_source.get_organization(source_org)
        migration_status = {}
        migration_details = {}
        
        if not teams_to_migrate:
            teams_to_migrate = [team.slug for team in source_org_obj.get_teams()]
        
        # log_and_print(f"Teams to migrate: {', '.join(teams_to_migrate)}")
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
                
                # Create or update team in target organization
                target_team = create_or_update_team(
                    gh_target,
                    target_org,
                    team_name,
                    source_team.description or "",
                    source_team.privacy,
                    map_idp_groups
                )
                
                if target_team:
                    # Update IDP mapping status
                    if map_idp_groups:
                        team_details['idp_mapping_status'] = 'success'
                    
                    # If map_idp_groups is true, remove all existing members from target team
                    # because membership will be managed by IDP group mapping
                    if map_idp_groups:
                        try:
                            log_and_print(f"IDP groups mapping enabled: Removing all existing members from target team '{team_name}'")
                            
                            # Get all members from the target team
                            target_members = list(target_team.get_members())
                            if target_members:
                                member_usernames = [member.login for member in target_members]
                                token = os.getenv("GH_TARGET_TOKEN")
                                
                                # Remove all members from the target team
                                success_count, failed_count, details = remove_users_from_team(
                                    target_org, team_name, token, member_usernames)
                                
                                log_and_print(f"Removed {success_count} members from team '{team_name}', {failed_count} failed")
                                if failed_count > 0:
                                    log_and_print(f"Failed to remove some members from team '{team_name}'.", "warning")
                            else:
                                log_and_print(f"No existing members found in target team '{team_name}'")
                        except Exception as e:
                            log_and_print(f"Error removing existing members from team '{team_name}': {str(e)}", "error")
                    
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
            
    except RateLimitExceededException:
        handle_rate_limit(gh_source)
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
    
    create_url = f'https://api.github.com/orgs/{org_name}/teams'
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
    
    for username in users:
        username = username.strip()
        if not username:
            continue
            
        remove_url = f'https://api.github.com/orgs/{org_name}/teams/{team_slug}/memberships/{username}'
        
        try:
            log_and_print(f"Removing user '{username}' from team '{team_slug}'")
            response = requests.delete(remove_url, headers=headers, verify=False)
            
            if response.status_code in [204, 404]:  # 204: Success, 404: User not in team
                success_count += 1
                details.append(f"{username}: Success - Removed from team")
                log_and_print(f"Successfully removed user '{username}' from team '{team_slug}'", "success")
            else:
                failed_count += 1
                details.append(f"{username}: Failed - {response.status_code} - {response.text}")
                log_and_print(f"Failed to remove user '{username}': {response.status_code} - {response.text}", "error")
        except Exception as e:
            failed_count += 1
            details.append(f"{username}: Failed - {str(e)}")
            log_and_print(f"Error removing user '{username}': {str(e)}", "error")
    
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
    
    url = f'https://api.github.com/orgs/{org_name}/external-groups/{group_id}'
    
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

def map_external_group_to_team(org_name, team_slug, token, group_id):
    """Map an external group to a GitHub team
    
    Args:
        org_name: Name of the organization
        team_slug: Slug of the team
        token: GitHub token
        group_id: External group ID
    
    Returns:
        bool: True if successful, False otherwise
    """
    # First verify the group exists
    group_data = get_external_group_id(org_name, token, group_id)
    if not group_data:
        log_and_print(f"Cannot map team to non-existent group ID '{group_id}'", "error")
        return False
    
    headers = {
        'Accept': 'application/vnd.github.v3+json',
        'Authorization': f'Bearer {token}',
        'Content-Type': 'application/json'
    }
    
    url = f'https://api.github.com/orgs/{org_name}/teams/{team_slug}/external-groups'
    data = {
        'group_id': group_id
    }
    
    try:
        log_and_print(f"Mapping team '{team_slug}' to external group '{group_data.get('group_name')}' with ID '{group_id}'")
        response = requests.put(url, headers=headers, json=data, verify=False)
        
        if response.status_code in [200, 201]:
            log_and_print(f"Successfully mapped team '{team_slug}' to external group '{group_data.get('group_name')}'", "success")
            return True
        else:
            log_and_print(f"Failed to map team to external group: {response.status_code} - {response.text}", "error")
            return False
    except Exception as e:
        log_and_print(f"Error mapping team to external group: {str(e)}", "error")
        return False

def main():
    """Main function"""
    args = parse_args()
    
    setup_logging(args.output_folder)
    
    # Get GitHub tokens
    source_token = os.getenv(args.source_token_env)
    if not source_token:
        raise ValueError(f"Environment variable '{args.source_token_env}' not set or empty")
    
    target_token = os.getenv(args.target_token_env)
    if not target_token:
        raise ValueError(f"Environment variable '{args.target_token_env}' not set or empty")
    
    try:
        # Configure SSL verification
        source_verify = args.source_cert_path if args.source_cert_path else True
        target_verify = args.target_cert_path if args.target_cert_path else True
        
        # Suppress SSL warnings if using custom certificates
        if args.source_cert_path or args.target_cert_path:
            import urllib3
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        
        # Initialize GitHub clients
        GH_SOURCE_BASE_API_URL = "https://api.github.com"
        GH_TARGET_BASE_API_URL = "https://api.github.com"
        
        gh_source = Github(
            auth=Auth.Token(source_token),
            verify=source_verify,
            base_url=GH_SOURCE_BASE_API_URL
        )
        gh_target = Github(
            auth=Auth.Token(target_token),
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
