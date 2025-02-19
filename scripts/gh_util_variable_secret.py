import os
import logging
import datetime
import argparse
from github import Github
from github.GithubException import GithubException
import json
import csv
from requests.adapters import HTTPAdapter
from requests.sessions import Session

def log_and_print(message, log_level='info'):
    """Write to log file and print to console with appropriate formatting"""
    RED = '\033[31m'
    GREEN = '\033[32m'
    ORANGE = '\033[38;5;214m'
    RESET = '\033[0m'
    
    log_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M%S')
    
    if log_level.lower() == 'error':
        logging.error(f": {message}")
        print(f"{RED}{log_datetime}: ERROR: {message}{RESET}")
    elif log_level.lower() == 'success':
        logging.info(f": {message}")
        print(f"{GREEN}{log_datetime}: SUCCESS: {message}{RESET}")
    else:
        logging.info(f": {message}")
        print(f"{log_datetime}: INFO: {message}")

def load_repositories_from_file(repo_file_path):
    """Load repository mappings from a file.
    
    Expected format:
    source_repo::target_repo
    
    Args:
        repo_file_path: Path to the repository mapping file
        
    Returns:
        List of tuples containing (source_repo, target_repo)
    """
    INPUT_FILE_DELIMITER = "::"
    repos = []
    try:
        with open(repo_file_path, 'r', encoding='utf-8-sig') as f:
            if repo_file_path.lower().endswith('.csv'):
                reader = csv.reader(f)
                for row in reader:
                    if row and not row[0].startswith('#'):
                        repos.append((row[0].strip(), row[1].strip()))
            else:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#'):
                        source_repo, target_repo = map(str.strip, line.split(INPUT_FILE_DELIMITER))
                        repos.append((source_repo, target_repo))
        
        log_and_print(f"Successfully loaded {len(repos)} repository mappings:")
        for source, target in repos:
            log_and_print(f"  {source} -> {target}")
        return repos
    except Exception as e:
        log_and_print(f"Error loading repository mappings: {str(e)}", 'error')
        raise

class CertificateGithub:
    def __init__(self, verify):
        self.verify = verify

    def __get__(self, obj, objtype=None):
        return self.verify

    def __set__(self, obj, value):
        self.verify = value

    def __delete__(self, obj):
        self.verify = True

    def get_adapter_class(self):
        class Adapter(HTTPAdapter):
            def __init__(_self, *args, **kwargs):
                super().__init__(*args, **kwargs)

            def init_poolmanager(_self, *args, **kwargs):
                kwargs['cert_reqs'] = 'CERT_NONE'
                super().init_poolmanager(*args, **kwargs)

        return Adapter

    def __call__(self, *args, **kwargs):
        return Session(
            verify=self.verify,
            mount='https://',
            adapter=self.get_adapter_class(),
            **self.__dict__,
        )

def create_github_client(base_url, token, cert_path=None):
    """Create a GitHub client with certificate validation."""
    try:
        github_client = Github(token, base_url=base_url, verify=cert_path)
        return github_client
    except Exception as e:
        log_and_print(f"Error creating GitHub client: {str(e)}", 'error')
        raise

def migrate_secrets(source_repo, target_repo, ghes_client, ghec_client):
    """Migrate secrets from source to target repository."""
    try:
        source = ghes_client.get_repo(source_repo)
        target = ghec_client.get_repo(target_repo)
        
        secrets = source.get_secrets()
        log_and_print(f"Found {secrets.totalCount} secrets in source repository {source_repo}")
        
        for secret in secrets:
            try:
                target.create_secret(secret.name, "placeholder_value")
                log_and_print(f"Created secret placeholder: {secret.name}")
            except GithubException as e:
                if e.status == 422:  # Secret already exists
                    log_and_print(f"Secret already exists in target: {secret.name}")
                else:
                    raise
    except Exception as e:
        log_and_print(f"Error during secrets migration: {str(e)}", 'error')

def migrate_variables(source_repo, target_repo, ghes_client, ghec_client):
    """Migrate variables from source to target repository."""
    try:
        source = ghes_client.get_repo(source_repo)
        target = ghec_client.get_repo(target_repo)
        
        variables = source.get_variables()
        log_and_print(f"Found {variables.totalCount} variables in source repository {source_repo}")
        
        for variable in variables:
            try:
                target.create_variable(variable.name, variable.value)
                log_and_print(f"Created variable: {variable.name}")
            except GithubException as e:
                if e.status == 422:  # Variable already exists
                    log_and_print(f"Variable already exists in target: {variable.name}")
                else:
                    raise
    except Exception as e:
        log_and_print(f"Error during variables migration: {str(e)}", 'error')

def main():
    """Main function to handle secrets and variables migration."""
    parser = argparse.ArgumentParser(description="Migrate GitHub repository secrets and variables between repositories")
    parser.add_argument('-i', '--input_file', type=str, required=True, 
                       help="Input file containing repository mappings (format: source_repo::target_repo)")
    parser.add_argument('-st', '--source_token_env', type=str, required=True, 
                       help="Environment variable name for Source GitHub token")
    parser.add_argument('-dt', '--target_token_env', type=str, required=True, 
                       help="Environment variable name for Target GitHub token")
    parser.add_argument('-sc', '--source_cert_path', type=str, 
                       help="Path to Source GitHub certificate")
    parser.add_argument('-tc', '--target_cert_path', type=str, 
                       help="Path to Target GitHub certificate")
    parser.add_argument('-o', '--output_folder', type=str, default='./output', 
                       help="Output folder for logs")
    
    args = parser.parse_args()
    
    # Create output directory if it doesn't exist
    os.makedirs(args.output_folder, exist_ok=True)
    
    # Setup logging
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')
    logging.basicConfig(
        filename=f"{args.output_folder}/VARIABLES_SECRETS_MIGRATION_LOG_{current_datetime}.log",
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )
    
    # Get GitHub tokens from environment variables
    source_token = os.getenv(args.source_token_env)
    if not source_token:
        raise ValueError(f"Environment variable '{args.source_token_env}' not set or empty")
    
    target_token = os.getenv(args.target_token_env)
    if not target_token:
        raise ValueError(f"Environment variable '{args.target_token_env}' not set or empty")
    
    try:
        # Read repository mappings from input file
        repo_mappings = load_repositories_from_file(args.input_file)
        log_and_print("\n=== Starting Variables and Secrets Migration ===")
        
        # Initialize GitHub clients
        source_url = "https://api.github.com"
        target_url = "https://api.github.com"
        
        source_client = create_github_client(source_url, source_token, args.source_cert_path)
        target_client = create_github_client(target_url, target_token, args.target_cert_path)
        
        # Process each repository mapping
        for source_repo, target_repo in repo_mappings:
            log_and_print(f"\nProcessing repository pair:")
            log_and_print(f"Source: {source_repo}")
            log_and_print(f"Target: {target_repo}")
            
            # Migrate variables first
            log_and_print(f"\n-> Starting Variables Migration")
            migrate_variables(source_repo, target_repo, source_client, target_client)
            
            # Then migrate secrets
            log_and_print(f"\n-> Starting Secrets Migration")
            migrate_secrets(source_repo, target_repo, source_client, target_client)
            
            log_and_print(f"\nCompleted variables and secrets migration for {source_repo} -> {target_repo}", 'success')
        
        log_and_print("\n=== Variables and Secrets Migration Completed Successfully ===", 'success')
        
    except Exception as e:
        log_and_print(f"Fatal error during variables and secrets migration: {str(e)}", 'error')
        raise
    finally:
        if 'source_client' in locals():
            source_client.close()
        if 'target_client' in locals():
            target_client.close()

if __name__ == "__main__":
    main()
