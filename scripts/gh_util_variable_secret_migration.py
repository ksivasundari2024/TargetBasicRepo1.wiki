import requests
import base64
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives import hashes

# Configuration
CERT_PATH_GHES = "C:/00_Projects/CERTs/ZscalerRootCA.crt"
CERT_PATH_GHEC = "C:/00_Projects/CERTs/ZscalerRootCA.crt"
GHES_URL = "https://api.github.com"
GHEC_URL = "https://api.github.com"
GHES_TOKEN = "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"
GHEC_TOKEN = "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"

# Mapping of source (GHES) to target (GHEC) repositories
REPO_MAPPING = {
    "zilvertonz/usmg-capgemini-migration-utilities": "zilvertonz/TEST-capgemini-migration-DELETE",
    # Add more mappings as needed
}

def get_public_key(github_url, repo_full_name, cert_path):
    """Fetch the public key for encrypting secrets."""
    headers = {"Authorization": f"token {GHES_TOKEN}"}
    url = f"{github_url}/repos/{repo_full_name}/actions/secrets/public-key"
    response = requests.get(url, headers=headers, cert=cert_path)
    response.raise_for_status()
    return response.json()

def encrypt_secret(public_key, secret_value):
    """Encrypt the secret value using the public key."""
    key = base64.b64decode(public_key['key'])
    encrypted = rsa.encrypt(
        secret_value.encode(),
        rsa.RSAPublicKey.load(key).public_key(),
        padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()), algorithm=hashes.SHA256(), label=None)
    )
    return base64.b64encode(encrypted).decode()

def migrate_secrets(source_repo, target_repo):
    """Migrate secrets from a source repository to a target repository."""
    try:
        # Fetch secrets from GHES
        headers = {"Authorization": f"token {GHES_TOKEN}"}
        ghes_url = f"{GHES_URL}/repos/{source_repo}/actions/secrets"
        ghes_response = requests.get(ghes_url, headers=headers, cert=CERT_PATH_GHES)
        ghes_response.raise_for_status()
        secrets = ghes_response.json().get('secrets', [])

        # Fetch public key for GHEC
        ghec_public_key = get_public_key(GHEC_URL, target_repo, CERT_PATH_GHEC)

        # Migrate each secret
        for secret in secrets:
            encrypted_value = encrypt_secret(ghec_public_key, secret['value'])
            ghec_url = f"{GHEC_URL}/repos/{target_repo}/actions/secrets/{secret['name']}"
            payload = {"encrypted_value": encrypted_value, "key_id": ghec_public_key['key_id']}
            response = requests.put(ghec_url, json=payload, headers=headers, cert=CERT_PATH_GHEC)
            response.raise_for_status()
            print(f"Secret {secret['name']} migrated successfully from {source_repo} to {target_repo}.")

    except requests.RequestException as e:
        print(f"Error migrating secrets for {source_repo}: {e}")

def migrate_variables(source_repo, target_repo):
    """Migrate variables from a source repository to a target repository."""
    print(f"Migrate variables from a source repository to a target repository.")
    try:
        # Fetch variables from GHES
        headers = {"Authorization": f"token {GHES_TOKEN}"}
        ghes_url = f"{GHES_URL}/repos/{source_repo}/actions/variables"
        ghes_response = requests.get(ghes_url, headers=headers, cert=CERT_PATH_GHES)
        ghes_response.raise_for_status()
        variables = ghes_response.json().get('variables', [])

        # Migrate each variable
        for variable in variables:
            ghec_url = f"{GHEC_URL}/repos/{target_repo}/actions/variables/{variable['name']}"
            payload = {"value": variable['value']}
            response = requests.put(ghec_url, json=payload, headers=headers, cert=CERT_PATH_GHEC)
            response.raise_for_status()
            print(f"Variable {variable['name']} migrated successfully from {source_repo} to {target_repo}.")

    except requests.RequestException as e:
        print(f"Error migrating variables for {source_repo}: {e}")

def main():
    """Main function to manage migration."""
    print(f"Main function to manage migration.")
    for source_repo, target_repo in REPO_MAPPING.items():
        print(f"Starting migration for secrets and variables from {source_repo} to {target_repo}...")
        migrate_variables(source_repo, target_repo)
        migrate_secrets(source_repo, target_repo)
    print("Migration completed.")

if __name__ == "__main__":
    main()
