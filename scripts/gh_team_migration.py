import os
import csv
import datetime
import argparse
import logging
import time
from github import Github
from github import Auth
from github.GithubException import GithubException, RateLimitExceededException, UnknownObjectException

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

def write_migration_summary(migration_summary_file_path, team_name, status, users_status=None, error_message=""):
    """Write migration status to CSV file"""
    timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    # Create the directory if it doesn't exist
    os.makedirs(os.path.dirname(migration_summary_file_path), exist_ok=True)
    
    # Check if file exists to write headers
    file_exists = os.path.isfile(migration_summary_file_path)
    
    with open(migration_summary_file_path, 'a', newline='') as csvfile:
        fieldnames = ['timestamp', 'team_name', 'status', 'users_migrated', 'users_skipped', 'users_failed', 'user_details', 'error_message']
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        
        if not file_exists:
            writer.writeheader()
        
        # Initialize user statistics
        users_migrated = 0
        users_skipped = 0
        users_failed = 0
        user_details = []
        
        # Process user status if provided
        if users_status:
            for username, user_status in users_status.items():
                if user_status.get('status') == 'success':
                    users_migrated += 1
                    user_details.append(f"{username}: Successful - {user_status.get('role', 'member')}")
                elif user_status.get('status') == 'skipped':
                    users_skipped += 1
                    user_details.append(f"{username}: Skipped - {user_status.get('reason', 'Unknown reason')}")
                else:
                    users_failed += 1
                    user_details.append(f"{username}: Failed - {user_status.get('error', 'Unknown error')}")
        
        writer.writerow({
            'timestamp': timestamp,
            'team_name': team_name,
            'status': status,
            'users_migrated': users_migrated,
            'users_skipped': users_skipped,
            'users_failed': users_failed,
            'user_details': '; '.join(user_details) if user_details else 'No user details available',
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

def create_or_update_team(gh_target, org_name, team_name, description="", privacy="closed"):
    """Create a new team or get existing team in target organization"""
    try:
        org = gh_target.get_organization(org_name)
        try:
            team = next(team for team in org.get_teams() if team.name == team_name)
            log_and_print(f"Team '{team_name}' already exists in organization '{org_name}'", "warning")
            return team
        except StopIteration:
            team = org.create_team(
                name=team_name,
                description=description,
                privacy=privacy
            )
            log_and_print(f"Created team '{team_name}' in organization '{org_name}'", "success")
            return team
    except RateLimitExceededException:
        handle_rate_limit(gh_target)
        return create_or_update_team(gh_target, org_name, team_name, description, privacy)  # Retry after rate limit reset
    except Exception as e:
        log_and_print(f"Error creating/updating team '{team_name}' in '{org_name}': {str(e)}", "error")
        return None

def migrate_team_members(source_team, target_team, gh_target, target_org):
    """Migrate members from source team to target team"""
    success = True
    users_status = {}
    
    try:
        # Get all members with their roles from source team
        members = get_team_members(source_team)
        log_and_print(f"Found {len(members)} members in source team '{source_team.name}'", "info")
        
        for username, role in members:
            try:
                if not username or not username.strip():
                    log_and_print(f"Invalid username found in team '{source_team.name}'. Skipping...", "warning")
                    users_status[username] = {'status': 'skipped', 'reason': 'Invalid username'}
                    continue

                username = username.strip()
                log_and_print(f"Processing user '{username}' for team '{target_team.name}'", "info")
                
                # First validate the user exists on GitHub
                validated_username = validate_user(gh_target, username)
                if not validated_username:
                    log_and_print(f"User '{username}' not found on GitHub. Skipping...", "warning")
                    users_status[username] = {'status': 'skipped', 'reason': 'not found'}
                    continue
                
                # Check if user exists and is an owner
                if is_org_owner(gh_target, target_org, validated_username):
                    log_and_print(f"User '{validated_username}' is an owner of organization '{target_org}'. Skipping team membership...", "warning")
                    users_status[validated_username] = {'status': 'skipped', 'reason': 'Organization owner'}
                    continue

                # Check if user exists in target organization
                if not user_exists_in_org(gh_target, target_org, validated_username):
                    log_and_print(f"User '{validated_username}' does not exist in organization '{target_org}'. Skipping...", "warning")
                    users_status[validated_username] = {'status': 'skipped', 'reason': 'Not a member of target organization'}
                    continue

                try:
                    # Check current role
                    log_and_print(f"Checking current role for user '{validated_username}' in team '{target_team.name}'", "info")
                    current_role = get_team_member_role(target_team, validated_username)
                    
                    if current_role:
                        if current_role == role:
                            log_and_print(f"User '{validated_username}' already has role '{role}' in team '{target_team.name}'. Skipping...", "warning")
                            users_status[validated_username] = {'status': 'skipped', 'reason': f'Already has role {role}'}
                            continue
                        else:
                            log_and_print(f"Updating role for '{validated_username}' from '{current_role}' to '{role}' in team '{target_team.name}'", "info")
                    
                    # Add or update team membership
                    log_and_print(f"Adding/Updating user '{validated_username}' with role '{role}' to team '{target_team.name}'", "info")
                    if add_team_membership(target_team, gh_target, validated_username, role):
                        log_and_print(f"Successfully {'updated' if current_role else 'added'} {validated_username} as {role} to team '{target_team.name}'", "success")
                        users_status[validated_username] = {'status': 'success', 'role': role}
                    else:
                        log_and_print(f"Failed to add user '{validated_username}' to team '{target_team.name}'", "error")
                        users_status[validated_username] = {'status': 'failed', 'error': 'Failed to add user to team'}
                        success = False
                    
                except GithubException as e:
                    error_msg = ""
                    if e.status == 404:
                        error_msg = "User not found when adding to team. They may need to accept the organization invitation first."
                        log_and_print(f"User '{validated_username}' not found when adding to team. They may need to accept the organization invitation first.", "warning")
                    elif e.status == 422:
                        error_msg = "Cannot add user to team. User may need to accept organization invitation first."
                        log_and_print(f"Cannot add user '{validated_username}' to team. User may need to accept organization invitation first.", "warning")
                    else:
                        error_msg = e.data.get('message', str(e))
                        log_and_print(f"GitHub API Error adding {validated_username} to team '{target_team.name}': {error_msg}", "error")
                        success = False
                    users_status[validated_username] = {'status': 'failed', 'error': error_msg}
                    
            except RateLimitExceededException:
                handle_rate_limit(gh_target)
                continue  # Will retry in the next iteration
            except Exception as e:
                error_msg = f"Unexpected error: {str(e)}"
                log_and_print(f"Unexpected error adding {username} to team '{target_team.name}': {str(e)}", "error")
                log_and_print(f"Error type: {type(e)}", "error")
                log_and_print(f"Error details: {str(e)}", "error")
                users_status[username] = {'status': 'failed', 'error': error_msg}
                success = False
        
        # Write summary after processing all users
        write_migration_summary(
            os.path.join("output", "migration_summary.csv"),
            target_team.name,
            "success" if success else "failed",
            users_status,
            "" if success else "Some users could not be migrated"
        )
        
        return success
    except Exception as e:
        error_msg = f"Error migrating members: {str(e)}"
        log_and_print(f"Error migrating members for team '{source_team.name}': {str(e)}", "error")
        log_and_print(f"Error type: {type(e)}", "error")
        log_and_print(f"Error details: {str(e)}", "error")
        
        write_migration_summary(
            os.path.join("output", "migration_summary.csv"),
            target_team.name if target_team else "Unknown Team",
            "failed",
            users_status,
            error_msg
        )
        return False

def migrate_teams(gh_source, gh_target, source_org, target_org, teams_to_migrate=None):
    """Migrate teams from source to target organization"""
    try:
        source_org_obj = gh_source.get_organization(source_org)
        
        # Get all teams from source organization
        source_teams = source_org_obj.get_teams()
        
        for source_team in source_teams:
            # Skip if team is not in the list to migrate
            if teams_to_migrate and source_team.name not in teams_to_migrate:
                continue
                
            log_and_print(f"Processing team: {source_team.name}")
            
            # Create or get team in target organization
            target_team = create_or_update_team(
                gh_target,
                target_org,
                source_team.name,
                description=source_team.description or "",
                privacy=source_team.privacy
            )
            
            if target_team:
                # Migrate team members
                success = migrate_team_members(source_team, target_team, gh_target, target_org)
                status = "success" if success else "partial_success"
            else:
                status = "failed"
                
            write_migration_summary(
                os.path.join("output", "migration_summary.csv"),
                source_team.name,
                status
            )
            
    except RateLimitExceededException:
        handle_rate_limit(gh_source)
        migrate_teams(gh_source, gh_target, source_org, target_org, teams_to_migrate)  # Retry after rate limit reset
    except Exception as e:
        log_and_print(f"Error during team migration: {str(e)}", "error")

def main():
    parser = argparse.ArgumentParser(description="Migrate teams and their members between GitHub organizations")
    parser.add_argument('-so', '--source_org', type=str, required=True, help="Source GitHub organization name")
    parser.add_argument('-to', '--target_org', type=str, required=True, help="Target GitHub organization name")
    parser.add_argument('-st', '--source_token_env', type=str, required=True, help="Environment variable name for Source GitHub token")
    parser.add_argument('-dt', '--target_token_env', type=str, required=True, help="Environment variable name for Target GitHub token")
    parser.add_argument('-sc', '--source_cert_path', type=str, help="Path to Source GitHub certificate")
    parser.add_argument('-tc', '--target_cert_path', type=str, help="Path to Target GitHub certificate")
    parser.add_argument('-t', '--teams', type=str, help="Comma-separated list of team names to migrate (optional, migrates all teams if not specified)")
    parser.add_argument('-o', '--output_folder', type=str, default='./output', help="Output folder for logs and summary")
    
    args = parser.parse_args()
    
    # Create output directory if it doesn't exist
    os.makedirs(args.output_folder, exist_ok=True)
    
    # Setup logging
    global migration_summary_file_path
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')
    migration_summary_file_path = f"{args.output_folder}/TEAM_MIGRATION_STATUS_{current_datetime}.csv"
    logging.basicConfig(
        filename=f"{args.output_folder}/TEAM_MIGRATION_LOG_{current_datetime}.log",
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )
    
    # Get GitHub tokens
    source_token = os.getenv(args.source_token_env)
    if not source_token:
        raise ValueError(f"Environment variable '{args.source_token_env}' not set or empty")
    
    target_token = os.getenv(args.target_token_env)
    if not target_token:
        raise ValueError(f"Environment variable '{args.target_token_env}' not set or empty")
    
    try:
        # Initialize GitHub clients
        GH_SOURCE_BASE_API_URL = "https://api.github.com"
        GH_TARGET_BASE_API_URL = "https://api.github.com"

        gh_source = Github(base_url=GH_SOURCE_BASE_API_URL, auth=Auth.Token(str(source_token)), verify=args.source_cert_path if args.source_cert_path else None)
        gh_target = Github(base_url=GH_TARGET_BASE_API_URL, auth=Auth.Token(str(target_token)), verify=args.target_cert_path if args.target_cert_path else None)
        
        # Parse teams list if provided
        teams_to_migrate = [t.strip() for t in args.teams.split(',')] if args.teams else None
        
        # Start migration
        migrate_teams(
            gh_source,
            gh_target,
            args.source_org,
            args.target_org,
            teams_to_migrate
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
