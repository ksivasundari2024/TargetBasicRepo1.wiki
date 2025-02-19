import os
import logging
import datetime
import argparse
import json
import csv
from github import Github
from github.GithubException import GithubException
from requests.adapters import HTTPAdapter
from requests.sessions import Session
import sys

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
    elif log_level.lower() == 'warning':
        logging.warning(f": {message}")
        print(f"{ORANGE}{log_datetime}: WARNING: {message}{RESET}")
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
                if e.status == 409 or e.status == 422:  # Variable already exists
                    log_and_print(f"Variable '{variable.name}' already exists in target repository", 'warning')
                else:
                    raise
    except Exception as e:
        log_and_print(f"Error during variables migration: {str(e)}", 'error')

def migrate_secrets(source_repo, target_repo, ghes_client, ghec_client, secret_type='actions', dry_run=False, skip_existing=False):
    """Migrate secrets from source to target repository."""
    try:
        source = ghes_client.get_repo(source_repo)
        target = ghec_client.get_repo(target_repo)
        
        secrets = source.get_secrets(secret_type=secret_type)
        log_and_print(f"Found {secrets.totalCount} {secret_type} secrets in source repository {source_repo}")
        
        migration_summary = {
            'successful': [],
            'skipped': [],
            'failed': []
        }
        
        created_secrets = []
        for secret in secrets:
            try:
                if dry_run:
                    log_and_print(f"[DRY RUN] Would create {secret_type} secret: {secret.name}", "info")
                    continue
                    
                try:
                    target.get_secret(secret.name)
                    if skip_existing:
                        log_and_print(f"Skipping existing {secret_type.title()} secret: {secret.name}", "info")
                        migration_summary['skipped'].append(secret.name)
                        continue
                    else:
                        log_and_print(f"{secret_type.title()} secret '{secret.name}' already exists in target repository", 'warning')
                except GithubException as e:
                    if e.status == 404:  # Secret doesn't exist
                        target.create_secret(secret.name, "placeholder_value")
                        created_secrets.append(secret.name)
                        migration_summary['successful'].append(secret.name)
                        log_and_print(f"Created {secret_type} secret placeholder: {secret.name} (Action Required: Update actual value via GitHub Settings > Secrets or 'gh secret set {secret.name}')", "warning")
            except Exception as e:
                migration_summary['failed'].append({'name': secret.name, 'error': str(e)})
                log_and_print(f"Failed to migrate secret {secret.name}: {str(e)}", "error")
        
        return migration_summary
                
    except Exception as e:
        log_and_print(f"Error during {secret_type} secrets migration: {str(e)}", 'error')
        return None

def migrate_codespaces_secrets(source_repo, target_repo, ghes_client, ghec_client, dry_run=False, skip_existing=False):
    """Migrate Codespaces secrets from source to target repository."""
    try:
        source = ghes_client.get_repo(source_repo)
        target = ghec_client.get_repo(target_repo)
        
        # Check if Codespaces secrets API is supported
        if not hasattr(source, 'get_codespaces_secrets'):
            log_and_print("Skipping Codespaces secrets - API not supported in current PyGithub version", 'warning')
            return
            
        codespaces_secrets = source.get_codespaces_secrets()
        log_and_print(f"Found {codespaces_secrets.totalCount} Codespaces secrets in source repository {source_repo}")
        
        migration_summary = {
            'successful': [],
            'skipped': [],
            'failed': []
        }
        
        created_secrets = []
        for secret in codespaces_secrets:
            try:
                if dry_run:
                    log_and_print(f"[DRY RUN] Would create Codespaces secret: {secret.name}", "info")
                    continue
                    
                try:
                    target.get_codespaces_secret(secret.name)
                    if skip_existing:
                        log_and_print(f"Skipping existing Codespaces secret: {secret.name}", "info")
                        migration_summary['skipped'].append(secret.name)
                        continue
                    else:
                        log_and_print(f"Codespaces secret '{secret.name}' already exists in target repository", 'warning')
                except GithubException as e:
                    if e.status == 404:  # Secret doesn't exist
                        target.create_codespaces_secret(secret.name, "placeholder_value")
                        created_secrets.append(secret.name)
                        migration_summary['successful'].append(secret.name)
                        log_and_print(f"Created Codespaces secret placeholder: {secret.name} (Action Required: Update actual value via GitHub Settings > Codespaces or 'gh codespace secret set {secret.name}')", "warning")
            except Exception as e:
                migration_summary['failed'].append({'name': secret.name, 'error': str(e)})
                log_and_print(f"Failed to migrate secret {secret.name}: {str(e)}", "error")
        
        return migration_summary
                
    except Exception as e:
        log_and_print(f"Error during Codespaces secrets migration: {str(e)}", 'error')
        return None

def migrate_dependabot_secrets(source_repo, target_repo, ghes_client, ghec_client, dry_run=False, skip_existing=False):
    """Migrate Dependabot secrets from source to target repository."""
    return migrate_secrets(source_repo, target_repo, ghes_client, ghec_client, secret_type='dependabot', dry_run=dry_run, skip_existing=skip_existing)

def parse_arguments():
    parser = argparse.ArgumentParser(description="Migrate GitHub repository secrets and variables between repositories")
    parser.add_argument("-i", "--input_file", required=True, help="Input file containing repository mappings")
    parser.add_argument("-st", "--source_token_env", required=True, help="Environment variable name containing source GitHub token")
    parser.add_argument("-dt", "--target_token_env", required=True, help="Environment variable name containing target GitHub token")
    parser.add_argument("-sc", "--source_cert_path", help="Path to source GitHub certificate")
    parser.add_argument("-tc", "--target_cert_path", help="Path to target GitHub certificate")
    parser.add_argument("-o", "--output_folder", default="./output", help="Output folder for logs")
    parser.add_argument("--dry-run", action="store_true", help="Simulate the migration without making actual changes")
    parser.add_argument("--skip-existing", action="store_true", help="Skip items that already exist in target instead of warning")
    parser.add_argument("--secret-types", nargs="+", default=["actions", "dependabot", "codespaces"], 
                      help="Types of secrets to migrate: actions, dependabot, codespaces")
    parser.add_argument("--summary-file", help="Generate a JSON summary file of all migrations")
    parser.add_argument("--retry-failed", action="store_true", help="Retry failed migrations from previous run")
    return parser.parse_args()

def setup_logging(output_folder):
    current_datetime = datetime.datetime.now().strftime('%d%b%Y_%H%M')
    logging.basicConfig(
        filename=f"{output_folder}/VARIABLES_SECRETS_MIGRATION_LOG_{current_datetime}.log",
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s'
    )

def main():
    args = parse_arguments()
    
    # Initialize logging
    setup_logging(args.output_folder)
    
    # Load repository mappings
    repo_mappings = load_repositories_from_file(args.input_file)
    
    # Track overall migration results
    migration_results = {
        'start_time': datetime.datetime.now().isoformat(),
        'repositories': {}
    }
    
    # Get GitHub tokens from environment variables
    source_token = os.getenv(args.source_token_env)
    if not source_token:
        raise ValueError(f"Environment variable '{args.source_token_env}' not set or empty")
    
    target_token = os.getenv(args.target_token_env)
    if not target_token:
        raise ValueError(f"Environment variable '{args.target_token_env}' not set or empty")
    
    # Initialize GitHub clients
    source_url = "https://api.github.com"
    target_url = "https://api.github.com"
    
    source_client = create_github_client(source_url, source_token, args.source_cert_path)
    target_client = create_github_client(target_url, target_token, args.target_cert_path)
    
    for source_repo, target_repo in repo_mappings:
        repo_results = {
            'variables': None,
            'secrets': {},
            'status': 'pending'
        }
        
        try:
            # Migrate variables
            if not args.dry_run:
                migrate_variables(source_repo, target_repo, source_client, target_client)
                repo_results['variables'] = 'success'
            
            # Migrate different types of secrets
            for secret_type in args.secret_types:
                if secret_type == 'codespaces' and not hasattr(source_client.get_repo(source_repo), 'get_codespaces_secrets'):
                    log_and_print("Skipping Codespaces secrets - API not supported in current PyGithub version", 'warning')
                    continue
                    
                if secret_type == 'dependabot':
                    secret_summary = migrate_dependabot_secrets(
                        source_repo, target_repo, source_client, target_client,
                        dry_run=args.dry_run, skip_existing=args.skip_existing
                    )
                elif secret_type == 'codespaces':
                    secret_summary = migrate_codespaces_secrets(
                        source_repo, target_repo, source_client, target_client,
                        dry_run=args.dry_run, skip_existing=args.skip_existing
                    )
                else:
                    secret_summary = migrate_secrets(
                        source_repo, target_repo, source_client, target_client,
                        secret_type=secret_type, dry_run=args.dry_run,
                        skip_existing=args.skip_existing
                    )
                repo_results['secrets'][secret_type] = secret_summary
            
            repo_results['status'] = 'success'
            
        except Exception as e:
            repo_results['status'] = 'failed'
            repo_results['error'] = str(e)
            log_and_print(f"Failed to process repository pair {source_repo} -> {target_repo}: {str(e)}", 'error')
        
        migration_results['repositories'][f"{source_repo} -> {target_repo}"] = repo_results
    
    migration_results['end_time'] = datetime.datetime.now().isoformat()
    
    # Generate summary file if requested
    if args.summary_file:
        with open(args.summary_file, 'w') as f:
            json.dump(migration_results, f, indent=2)
            log_and_print(f"Migration summary written to {args.summary_file}")
    
    # Print final status
    successful = sum(1 for r in migration_results['repositories'].values() if r['status'] == 'success')
    failed = sum(1 for r in migration_results['repositories'].values() if r['status'] == 'failed')
    log_and_print(f"\nMigration Summary:", 'info')
    log_and_print(f"Successful: {successful}", 'success' if successful > 0 else 'info')
    log_and_print(f"Failed: {failed}", 'error' if failed > 0 else 'info')
    
    if failed > 0:
        sys.exit(1)
    
if __name__ == "__main__":
    main()
