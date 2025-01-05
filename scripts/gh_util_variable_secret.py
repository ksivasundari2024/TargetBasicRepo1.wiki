from github import Github
from github.Requester import Requester
from requests.adapters import HTTPAdapter
from requests.sessions import Session

# Configuration
GHES_CERT_PATH = "C:/00_Projects/CERTs/ZscalerRootCA.crt"
GHEC_CERT_PATH = "C:/00_Projects/CERTs/ZscalerRootCA.crt"
GHES_URL = "https://api.github.com"
GHEC_URL = "https://api.github.com"
GHES_TOKEN = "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"
GHEC_TOKEN = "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"

# Mapping of source to target repositories
REPO_MAPPING = {
    "zilvertonz/usmg-capgemini-migration-utilities": "zilvertonz/TEST-capgemini-migration-DELETE",
    # Add more mappings as needed
}


class CertificateGithub(Github):
    """Custom GitHub client that supports certificate-based authentication."""

    def __init__(self, base_url, cert_path, **kwargs):
        self.cert_path = cert_path
        super().__init__(base_url=base_url, **kwargs)

    def get_requester(self):
        """Override requester to use certificate-based authentication."""
        session = Session()
        session.cert = self.cert_path
        session.mount("https://", HTTPAdapter())
        return Requester(
            requester="pygithub",
            request_url=self.base_url,
            session=session,
            per_page=30,
            **self.__dict__,
        )
# Create a GitHub client with certificate validation
def create_github_client(base_url, token,  cert_path=None):
    """Create a GitHub client for either GHES or GHEC with certificate validation."""
    # Instantiate a regular Github client
    github_client = Github(token, base_url=base_url, verify=cert_path)
    return github_client


def migrate_secrets(source_repo, target_repo, ghes_client, ghec_client):
    """Migrate secrets from GHES to GHEC."""
    try:
        # Get source and target repositories
        ghes_repo = ghes_client.get_repo(source_repo)
        ghec_repo = ghec_client.get_repo(target_repo)

        # Get public key for GHEC repository
        target_public_key = ghec_repo.get_public_key()

        # Get secrets from GHES
        for secret in ghes_repo.get_secrets():
            encrypted_value = target_public_key.encrypt(secret.encrypted_value)
            # Create or update secret in GHEC
            ghec_repo.create_secret(secret.name, encrypted_value)
            print(f"Secret '{secret.name}' migrated from {source_repo} to {target_repo}.")
    except Exception as e:
        print(f"Error migrating secrets for {source_repo} to {target_repo}: {e}")


def migrate_variables(source_repo, target_repo, ghes_client, ghec_client):
    """Migrate variables from GHES to GHEC."""
    print(" Migrate variables from GHES to GHEC. ")
    try:
        # Get source and target repositories
        ghes_repo = ghes_client.get_repo(source_repo)
        ghec_repo = ghec_client.get_repo(target_repo)
        print(f" source -{ghes_repo} variables = {ghes_repo.get_variables()}")
        # Get variables from GHES
        for variable in ghes_repo.get_variables():
            # Create or update variable in GHEC
            ghec_repo.create_variable(variable.name, variable.value)
            print(f"Variable '{variable.name}' migrated from {source_repo} to {target_repo}.")
    except Exception as e:
        print(f"Error migrating variables for {source_repo} to {target_repo}: {e}")


def main():
    """Main function to handle secrets and variables migration."""
    # Initialize GHES and GHEC clients with certificates
    ghes_client = CertificateGithub(base_url=GHES_URL, cert_path=GHES_CERT_PATH)
    ghec_client = CertificateGithub(base_url=GHEC_URL, cert_path=GHEC_CERT_PATH)

    # Create GitHub clients for both GHES and GHEC with certificate validation
    ghes_client = create_github_client(GHES_URL,GHES_TOKEN, GHES_CERT_PATH)
    ghec_client = create_github_client(GHEC_URL,GHEC_TOKEN, cert_path=GHES_CERT_PATH)

    # Migrate secrets and variables for each repository mapping
    for source_repo, target_repo in REPO_MAPPING.items():
        print(f"Starting secrets and variables migration from {source_repo} to {target_repo}...")
        migrate_variables(source_repo, target_repo, ghes_client, ghec_client)
        migrate_secrets(source_repo, target_repo, ghes_client, ghec_client)

    print("Migration of secrets and variables completed...")


if __name__ == "__main__":
    main()
