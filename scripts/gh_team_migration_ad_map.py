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

def set_team_idp_group(team, group_name):
    """Map team to identity provider group in target organization using GitHub API
    
    Args:
        team: GitHub team object
        group_name: Identity provider group name (will use team name)
    """
    try:
        # Get the organization
        org = team.organization
        
        # Create the group mapping using the Teams API
        headers = team._requester._Requester__connection.session.headers
        api_url = f"{team._requester.base_url}/orgs/{org.login}/teams/{team.slug}/group-mapping"
        
        # Set up the group mapping payload
        mapping_data = {
            "groups": [
                {
                    "group_id": group_name,
                    "group_name": group_name,
                    "group_description": f"IDP group for GitHub team {team.name}"
                }
            ]
        }
        
        # Get SSL certificate if provided
        cert = None
        if hasattr(team._requester._Requester__connection, 'cert'):
            cert = team._requester._Requester__connection.cert
        
        # Make the API request to set group mapping
        response = team._requester._Requester__connection.session.patch(
            api_url,
            json=mapping_data,
            headers=headers,
            cert=cert,
            verify=True if cert else False
        )
        
        if response.status_code in [200, 201]:
            log_and_print(f"Successfully mapped team {team.name} to IDP group {group_name}", "success")
        else:
            # Fall back to description-based mapping if API call fails
            current_description = team.description or ""
            if f"[IDP_GROUP:{group_name}]" not in current_description:
                new_description = f"{current_description} [IDP_GROUP:{group_name}]".strip()
                team.edit(name=team.name, description=new_description)
                log_and_print(f"API mapping not available. Added IDP group mapping to description for team {team.name}", "warning")
            else:
                log_and_print(f"IDP group mapping already exists in description for team {team.name}", "info")
            
    except Exception as e:
        # Fall back to description-based mapping on any error
        try:
            current_description = team.description or ""
            if f"[IDP_GROUP:{group_name}]" not in current_description:
                new_description = f"{current_description} [IDP_GROUP:{group_name}]".strip()
                team.edit(name=team.name, description=new_description)
                log_and_print(f"API mapping failed. Added IDP group mapping to description for team {team.name}", "warning")
            else:
                log_and_print(f"IDP group mapping already exists in description for team {team.name}", "info")
        except Exception as inner_e:
            log_and_print(f"Error mapping IDP group for team {team.name}: {str(inner_e)}", "error")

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
        try:
            team = next(team for team in org.get_teams() if team.name == team_name)
            log_and_print(f"Team '{team_name}' already exists in organization '{org_name}' with privacy '{team.privacy}'", "warning")
            return team
        except StopIteration:
            # Create team with IDP group mapping in a single API call
            headers = {
                'Accept': 'application/vnd.github.v3+json',
                'Authorization': f'Bearer {os.getenv("GH_TARGET_TOKEN")}'
            }
            
            data = {
                'name': team_name,
                'description': description,
                'privacy': privacy,
                'notification_setting': 'notifications_enabled'
            }
            
            if map_idp_groups:
                data['idp_group_mapping'] = {
                    'groups': [team_name],
                    'group_id': team_name,
                    'sync_group_attributes': True
                }
            
            url = f'https://api.github.com/orgs/{org_name}/teams'
            response = gh_target._Github__requester.requestJsonAndCheck(
                'POST',
                url,
                headers=headers,
                input=data
            )
            
            # Get the newly created team by name instead of ID
            team = next(team for team in org.get_teams() if team.name == team_name)
            log_and_print(f"Created team '{team_name}' in organization '{org_name}' with privacy '{privacy}' and IDP group mapping")
            return team
            
    except Exception as e:
        log_and_print(f"Error creating/updating team '{team_name}' in '{org_name}': {str(e)}", "error")
        return None

def delete_team(gh_target, org_name, team_name):
    """Delete a team from the target organization
    Args:
        gh_target: GitHub instance for target organization
        org_name: Name of target organization
        team_name: Name of team to delete
    """
    try:
        org = gh_target.get_organization(org_name)
        try:
            team = next(team for team in org.get_teams() if team.name == team_name)
            team.delete()
            log_and_print(f"Successfully deleted team '{team_name}' from organization '{org_name}'")
            return True
        except StopIteration:
            log_and_print(f"Team '{team_name}' does not exist in organization '{org_name}'", "warning")
            return False
    except Exception as e:
        log_and_print(f"Error deleting team '{team_name}' from '{org_name}': {str(e)}", "error")
        return False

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

def migrate_teams(gh_source, gh_target, source_org, target_org, output_folder, teams_to_migrate=None, migrate_users=False, map_idp_groups=False):
    """Migrate teams from source to target organization"""
    try:
        source_org_obj = gh_source.get_organization(source_org)
        migration_status = {}
        migration_details = {}
        
        if not teams_to_migrate:
            teams_to_migrate = [team.slug for team in source_org_obj.get_teams()]
        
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
                    source_team.name,
                    description=source_team.description or "",
                    privacy=source_team.privacy,
                    map_idp_groups=map_idp_groups
                )
                
                if target_team:
                    # Update IDP mapping status
                    if map_idp_groups:
                        team_details['idp_mapping_status'] = 'success'
                    
                    # Migrate team members if flag is set
                    if migrate_users:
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
        
        return migration_status
            
    except RateLimitExceededException:
        handle_rate_limit(gh_source)
        return migrate_teams(gh_source, gh_target, source_org, target_org, output_folder, teams_to_migrate, migrate_users, map_idp_groups)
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
    parser.add_argument('--map-idp-groups', action='store_true', help='Map teams to IDP groups (default: False)')
    parser.add_argument('--delete-team', help='Delete specified team from target organization')
    return parser.parse_args()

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
        
        # If delete-team is specified, delete the team and exit
        if args.delete_team:
            delete_team(gh_target, args.target_org, args.delete_team)
            return
        
        # Start migration
        migrate_teams(
            gh_source,
            gh_target,
            args.source_org,
            args.target_org,
            args.output_folder,
            teams_to_migrate,
            migrate_users=args.migrate_users,
            map_idp_groups=args.map_idp_groups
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
