#!/usr/bin/env python3

import requests
import json
import argparse
import sys
import getpass
import urllib3
import os
import logging
import datetime
from urllib.parse import urlparse

# Global variables for tokens
SOURCE_TOKEN = None
TARGET_TOKEN = None

# Global variables for SSL verification
SOURCE_VERIFY_SSL = False
TARGET_VERIFY_SSL = False

# Global variables for API URLs
GH_SOURCE_BASE_URL = None
GH_SOURCE_BASE_API_URL = None
GH_TARGET_BASE_URL = "https://github.com"
GH_TARGET_BASE_API_URL = "https://api.github.com"

# Disable SSL warnings if using self-signed certificates with GHES
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

def log_and_print(message, log_level='info'):
    """Log and print messages with formatting based on log level.
    
    Args:
        message: The message to log and print
        log_level: The log level ('info', 'error', 'success', 'warning')
    """
    RED = '\033[31m'
    GREEN = '\033[32m'
    YELLOW = '\033[33m'
    RESET = '\033[0m'
    
    log_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M%S')
    
    if log_level == 'error':
        logging.error(f": {message}")
        print(f"{RED}{log_datetime}: {message} {RESET}")
    elif log_level == 'success':
        logging.info(f": {message}")
        print(f"{GREEN}{log_datetime}: {message} {RESET}")
    elif log_level == 'warning':
        logging.warning(f": {message}")
        print(f"{YELLOW}{log_datetime}: {message} {RESET}")
    else:
        logging.info(f": {message}")
        print(f"{log_datetime}: {message}")

class WebhookMigrator:
    def __init__(self):
        """Initialize the webhook migrator with necessary credentials."""
        global GH_SOURCE_BASE_URL, GH_SOURCE_BASE_API_URL
        
        # Set source API URLs
        GH_SOURCE_BASE_URL = GH_SOURCE_BASE_URL.rstrip('/')
        GH_SOURCE_BASE_API_URL = f"{GH_SOURCE_BASE_URL}/api/v3"
        
        # Headers for GHES (source) API requests
        self.ghes_headers = {
            "Authorization": f"token {SOURCE_TOKEN}",
            "Accept": "application/vnd.github.v3+json"
        }
        
        # Headers for GHEC (target) API requests
        self.ghec_headers = {
            "Authorization": f"token {TARGET_TOKEN}",
            "Accept": "application/vnd.github.v3+json"
        }
    
    def test_connections(self):
        """Test connections to both GHES and GHEC."""
        try:
            # Test GHES connection
            ghes_resp = requests.get(
                f"{GH_SOURCE_BASE_API_URL}/user", 
                headers=self.ghes_headers, 
                verify=SOURCE_VERIFY_SSL
            )
            ghes_resp.raise_for_status()
            ghes_user = ghes_resp.json()
            log_and_print(f"Successfully connected to GHES as {ghes_user['login']}", "success")
            
            # Test GHEC connection
            ghec_resp = requests.get(
                f"{GH_TARGET_BASE_API_URL}/user", 
                headers=self.ghec_headers,
                verify=TARGET_VERIFY_SSL
            )
            ghec_resp.raise_for_status()
            ghec_user = ghec_resp.json()
            log_and_print(f"Successfully connected to GHEC as {ghec_user['login']}", "success")
            
            return True
        except requests.RequestException as e:
            log_and_print(f"Connection test failed: {e}", "error")
            return False
    
    def get_enterprise_webhooks(self, enterprise):
        """Get all webhooks at the enterprise level from GHES."""
        url = f"{GH_SOURCE_BASE_API_URL}/enterprises/{enterprise}/hooks"
        webhooks = []
        
        try:
            page = 1
            while True:
                response = requests.get(
                    url, 
                    headers=self.ghes_headers, 
                    params={"per_page": 100, "page": page},
                    verify=SOURCE_VERIFY_SSL
                )
                response.raise_for_status()
                batch = response.json()
                
                if not batch:
                    break
                
                webhooks.extend(batch)
                page += 1
            
            log_and_print(f"Found {len(webhooks)} enterprise-level webhooks in GHES")
            return webhooks
        except requests.RequestException as e:
            log_and_print(f"Failed to get enterprise webhooks: {e}", "error")
            return []
    
    def get_org_webhooks(self, org):
        """Get all webhooks for an organization from GHES."""
        url = f"{GH_SOURCE_BASE_API_URL}/orgs/{org}/hooks"
        webhooks = []
        
        try:
            page = 1
            while True:
                response = requests.get(
                    url, 
                    headers=self.ghes_headers, 
                    params={"per_page": 100, "page": page},
                    verify=SOURCE_VERIFY_SSL
                )
                response.raise_for_status()
                batch = response.json()
                
                if not batch:
                    break
                
                webhooks.extend(batch)
                page += 1
            
            log_and_print(f"Found {len(webhooks)} webhooks for organization '{org}' in GHES")
            return webhooks
        except requests.RequestException as e:
            log_and_print(f"Failed to get org webhooks for '{org}': {e}", "error")
            return []
    
    def create_enterprise_webhook(self, enterprise, webhook_data):
        """Create webhook at the enterprise level in GHEC."""
        url = f"{GH_TARGET_BASE_API_URL}/enterprises/{enterprise}/hooks"
        
        # Extract only the required webhook parameters
        payload = {
            "config": webhook_data["config"],
            "events": webhook_data["events"],
            "active": webhook_data["active"]
        }
        
        # Add name and description if present
        if "name" in webhook_data:
            payload["name"] = webhook_data["name"]
        if "description" in webhook_data:
            payload["description"] = webhook_data["description"]
        
        try:
            response = requests.post(
                url, 
                headers=self.ghec_headers, 
                json=payload,
                verify=TARGET_VERIFY_SSL
            )
            response.raise_for_status()
            created = response.json()
            log_and_print(f"Created enterprise webhook in GHEC: {created['url']}", "success")
            return created
        except requests.RequestException as e:
            log_and_print(f"Failed to create enterprise webhook in GHEC: {e}", "error")
            if hasattr(e, 'response') and e.response:
                log_and_print(f"Response: {e.response.text}", "error")
            return None
    
    def create_org_webhook(self, org, webhook_data):
        """Create webhook at the organization level in GHEC."""
        url = f"{GH_TARGET_BASE_API_URL}/orgs/{org}/hooks"
        
        # Extract only the required webhook parameters
        payload = {
            "config": webhook_data["config"],
            "events": webhook_data["events"],
            "active": webhook_data["active"]
        }
        
        # Add name and description if present
        if "name" in webhook_data:
            payload["name"] = webhook_data["name"]
        if "description" in webhook_data:
            payload["description"] = webhook_data["description"]
        
        try:
            response = requests.post(
                url, 
                headers=self.ghec_headers, 
                json=payload,
                verify=TARGET_VERIFY_SSL
            )
            response.raise_for_status()
            created = response.json()
            log_and_print(f"Created org webhook for '{org}' in GHEC: {created['url']}", "success")
            return created
        except requests.RequestException as e:
            log_and_print(f"Failed to create org webhook for '{org}' in GHEC: {e}", "error")
            if hasattr(e, 'response') and e.response:
                log_and_print(f"Response: {e.response.text}", "error")
            return None
    
    def migrate_enterprise_webhooks(self, source_enterprise, target_enterprise=None):
        """Migrate all enterprise webhooks from GHES to GHEC."""
        if target_enterprise is None:
            target_enterprise = source_enterprise
        
        log_and_print(f"\nMigrating enterprise webhooks from '{source_enterprise}' to '{target_enterprise}'...")
        webhooks = self.get_enterprise_webhooks(source_enterprise)
        
        success_count = 0
        for webhook in webhooks:
            result = self.create_enterprise_webhook(target_enterprise, webhook)
            if result:
                success_count += 1
        
        log_and_print(f"Enterprise webhook migration: {success_count}/{len(webhooks)} successful", 
                     "success" if success_count == len(webhooks) else "warning")
    
    def migrate_org_webhooks(self, org_map):
        """Migrate organization webhooks for all orgs in the mapping."""
        for source_org, target_org in org_map.items():
            log_and_print(f"\nMigrating org webhooks from '{source_org}' to '{target_org}'...")
            webhooks = self.get_org_webhooks(source_org)
            
            success_count = 0
            for webhook in webhooks:
                result = self.create_org_webhook(target_org, webhook)
                if result:
                    success_count += 1
            
            status = "success" if success_count == len(webhooks) else "warning"
            log_and_print(f"Org webhook migration for '{source_org}': {success_count}/{len(webhooks)} successful", status)

def parse_arguments():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(description='Migrate webhooks from GHES to GHEC')
    parser.add_argument('--ghes-url', required=True, help='GHES base URL (e.g., https://github.example.com)')
    parser.add_argument('--source-token-env', required=True, help='Environment variable name for Source GitHub token')
    parser.add_argument('--target-token-env', required=True, help='Environment variable name for Target GitHub token')
    parser.add_argument('--source-cert-path', help='Path to SSL certificate file for GHES')
    parser.add_argument('--target-cert-path', help='Path to SSL certificate file for GHEC')
    parser.add_argument('--enterprise', help='Enterprise name to migrate webhooks from/to')
    parser.add_argument('--target-enterprise', help='Target enterprise name (if different from source)')
    parser.add_argument('--org-map', help='JSON file mapping source orgs to target orgs')
    parser.add_argument('--output', default='./output', help='Directory for log files')
    parser.add_argument('-v', '--verbose', action='store_true', help='Enable verbose logging')
    
    return parser.parse_args()

def setup_logging(output_dir, verbose=False):
    """Set up logging configuration."""
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)
    
    log_file = f"{output_dir}/webhook_migration_{datetime.datetime.now().strftime('%d%b%Y_%H%M')}.log"
    
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        filename=log_file,
        filemode='a'
    )
    
    return log_file

def main():
    """Main function to run the webhook migration."""
    global SOURCE_TOKEN, TARGET_TOKEN, SOURCE_VERIFY_SSL, TARGET_VERIFY_SSL, GH_SOURCE_BASE_URL
    
    args = parse_arguments()
    
    # Set source base URL
    GH_SOURCE_BASE_URL = args.ghes_url
    
    # Set up logging
    log_file = setup_logging(args.output, args.verbose)
    log_and_print(f"Webhook migration started. Log file: {log_file}")
    
    # Retrieve GitHub tokens from environment variables
    SOURCE_TOKEN = os.getenv(args.source_token_env)
    if not SOURCE_TOKEN:
        log_and_print(f"Environment variable '{args.source_token_env}' not set or empty", "error")
        sys.exit(1)
    
    TARGET_TOKEN = os.getenv(args.target_token_env)
    if not TARGET_TOKEN:
        log_and_print(f"Environment variable '{args.target_token_env}' not set or empty", "error")
        sys.exit(1)
    
    # Set SSL verification based on certificate paths
    SOURCE_VERIFY_SSL = args.source_cert_path if args.source_cert_path else False
    TARGET_VERIFY_SSL = args.target_cert_path if args.target_cert_path else True
    
    # Initialize webhook migrator
    migrator = WebhookMigrator()
    
    # Test connections
    if not migrator.test_connections():
        log_and_print("Connection test failed. Exiting.", "error")
        sys.exit(1)
    
    # Migrate enterprise webhooks if enterprise specified
    if args.enterprise:
        migrator.migrate_enterprise_webhooks(args.enterprise, args.target_enterprise)
    
    # Migrate org webhooks if org map specified
    if args.org_map:
        try:
            with open(args.org_map, 'r') as f:
                org_map = json.load(f)
            
            migrator.migrate_org_webhooks(org_map)
        except FileNotFoundError:
            log_and_print(f"Organization mapping file not found: {args.org_map}", "error")
            sys.exit(1)
        except json.JSONDecodeError:
            log_and_print(f"Invalid JSON in organization mapping file: {args.org_map}", "error")
            sys.exit(1)
    
    log_and_print("Webhook migration completed successfully.", "success")

if __name__ == "__main__":
    main()
