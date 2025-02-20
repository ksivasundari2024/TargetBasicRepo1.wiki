#!/usr/bin/env python3
"""
GitHub Token Permission Checker
This script verifies the permissions of GitHub tokens and ensures they have the required scopes
for various GitHub operations like repository, environment, and team management.
"""

import os
import sys
import argparse
import requests
from github import Github
from github.GithubException import GithubException

def check_token_permissions(token, base_url):
    """Check permissions associated with a GitHub token."""
    try:
        # Create GitHub client
        g = Github(base_url=base_url, login_or_token=token)
        
        # Get authenticated user
        user = g.get_user()
        print(f"\nAuthenticated as: {user.login}")
        
        # Check token scopes using REST API
        headers = {
            'Authorization': f'token {token}',
            'Accept': 'application/vnd.github.v3+json'
        }
        response = requests.get(f"{base_url}/user", headers=headers)
        scopes = response.headers.get('X-OAuth-Scopes', '').split(', ')
        
        print("\nToken Scopes:")
        if not scopes or scopes == ['']:
            print("  No scopes found! Token may be invalid or have no permissions.")
            return False
            
        for scope in sorted(scopes):
            print(f"  - {scope}")
        
        # Test common operations
        print("\nTesting Common Operations:")
        try:
            # Test repo access
            repos = user.get_repos()
            print("  ✓ Can list repositories")
        except GithubException as e:
            print("  ✗ Cannot list repositories")
        
        try:
            # Test organization access
            orgs = user.get_orgs()
            print("  ✓ Can list organizations")
        except GithubException as e:
            print("  ✗ Cannot list organizations")
        
        try:
            # Test team access (requires org membership)
            for org in user.get_orgs():
                org.get_teams()
                print(f"  ✓ Can list teams in {org.login}")
                break
        except GithubException as e:
            print("  ✗ Cannot list teams")
        
        return True
        
    except Exception as e:
        print(f"\nError checking token: {str(e)}")
        return False

def main():
    parser = argparse.ArgumentParser(description='Check GitHub token permissions')
    parser.add_argument('-t', '--token', help='GitHub token to check', required=True)
    parser.add_argument('-u', '--url', help='GitHub API URL (default: https://api.github.com)', 
                      default='https://api.github.com')
    
    args = parser.parse_args()
    
    print("\n=== GitHub Token Permission Checker ===")
    success = check_token_permissions(args.token, args.url)
    
    if not success:
        print("\nToken validation failed!")
        sys.exit(1)
    else:
        print("\nToken validation completed successfully!")

if __name__ == '__main__':
    main()
