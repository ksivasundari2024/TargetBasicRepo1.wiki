# GitHub Enterprise Importer Migration Utility

This utility script automates repository migrations using GitHub Enterprise Importer (GEI) through the GitHub CLI.

## Prerequisites

- Python 3.6+
- GitHub CLI (gh) installed and configured
- GitHub Personal Access Token with appropriate scopes for GitHub Enterprise Importer
- AWS credentials (optional, for using S3 storage)

## Features

- Migrate multiple repositories in batch mode from GitHub.com or GitHub Enterprise Server (GHES)
- Configure repository visibility (public, private, internal)
- Queue migrations for later execution or run immediately
- Force migration option to delete existing target repositories
- GHES support with SSL verification options
- Detailed logging including enhanced octoshift logs
- Repository locking control during migration (disabled by default)
- AWS S3 blob storage integration for large migrations
- Flexible token handling via environment variables or direct parameters
- Robust error handling with detailed feedback
- CSV summary report of migration results

## Installation

No additional Python packages are required beyond the standard library.

## Usage

### Basic Usage

```bash
# Set your GitHub Personal Access Tokens as environment variables
export GH_PAT=your_github_personal_access_token

# For GitHub.com to GitHub.com migrations
python util_gei_migration.py -r "path/to/repo_list.txt" -o "output_directory"

# For GHES to GitHub.com migrations
export GH_SOURCE_PAT=your_ghes_personal_access_token
python util_gei_migration.py -r "path/to/repo_list.txt" -o "output_directory" --ghes_api_url "https://github.example.com/api/v3"

# Using custom environment variable names for tokens
export MY_SOURCE_TOKEN=your_source_pat
export MY_TARGET_TOKEN=your_target_pat
python util_gei_migration.py -r "path/to/repo_list.txt" -st MY_SOURCE_TOKEN -tt MY_TARGET_TOKEN
```

### Command Line Arguments

- `-r, --repo_file`: Path to the file containing repository mappings (required)
- `-o, --output_folder`: Path to the folder where migration logs will be saved (default: './output')
- `-v, --visibility`: Default visibility for target repositories [public, private, internal, auto] (default: auto)
- `--no-queue`: Execute migrations immediately instead of queuing them
- `--enable-octoshift-logs`: Enable detailed octoshift logs for debugging
- `--ghes_api_url`: GitHub Enterprise Server API URL for GHES migrations (e.g., https://github.example.com/api/v3)
- `--skip-ssl-verification`: Skip SSL verification for GHES with self-signed certificates
- `--force`: Force migration even if target repository already exists (will delete existing target repository)
- `--lock-source-repo`: Lock source repository during migration (prevents writes to the source repository)

#### Authentication Options
- `-st, --source_token_env`: Environment variable name for Source GitHub personal access token
- `-tt, --target_token_env`: Environment variable name for Destination GitHub personal access token

#### AWS S3 Storage Options
- `--aws_bucket_name`: If using AWS, the name of the S3 bucket to upload the data archives to
- `--aws_access_key`: If uploading to S3, the AWS access key (if not provided, uses AWS_ACCESS_KEY_ID environment variable)
- `--aws_secret_key`: If uploading to S3, the AWS secret key (if not provided, uses AWS_SECRET_ACCESS_KEY environment variable)
- `--aws_session_token`: If using AWS, the AWS session token (if not provided, uses AWS_SESSION_TOKEN environment variable)
- `--aws_region`: If using AWS, the AWS region (if not provided, uses AWS_REGION environment variable)

### Authentication

The script supports flexible token handling:

1. **Default method** - Using environment variables:
   - `GH_PAT`: Required for all migrations (target GitHub instance)
   - `GH_SOURCE_PAT`: Required for GHES migrations (source GHES instance)
     - When migrating between GitHub.com instances, if `GH_SOURCE_PAT` is not set, the script will use `GH_PAT` for source authentication

2. **Custom environment variables** - Specify your own environment variable names:
   ```bash
   python util_gei_migration.py -st MY_SOURCE_TOKEN -tt MY_TARGET_TOKEN -r "path/to/repo_list.txt"
   ```

### Repository Mapping File Format

The repository mapping file should contain one mapping per line in the format:

```
source-org/source-repo::target-org/target-repo
```

Example:

```
source-org-test/java_repo_1::destination-org-test/java_repo_1
source-org-test/test_python_1::destination-org-test/test_python_1
# This is a comment line
source-org-test/java_docker_test111::destination-org-test/java_docker_test111
```

## Example Workflows

### GitHub.com to GitHub.com Migration

1. Create a repository mapping file (e.g., `repos_to_migrate.txt`):
   ```
   source-org/repo1::target-org/repo1
   source-org/repo2::target-org/repo2
   ```

2. Set your GitHub Personal Access Token:
   ```bash
   export GH_PAT=your_github_personal_access_token
   ```

3. Run the migration utility:
   ```bash
   python util_gei_migration.py -r repos_to_migrate.txt -o migration_output -v private
   ```

### GHES to GitHub.com Migration with Custom Token Environment Variables

1. Set your tokens in custom environment variables:
   ```bash
   export SOURCE_GHES_TOKEN=your_ghes_personal_access_token
   export TARGET_GITHUB_TOKEN=your_github_personal_access_token
   ```

2. Run the migration utility:
   ```bash
   python util_gei_migration.py -r repos_to_migrate.txt -o migration_output \
     -st SOURCE_GHES_TOKEN -tt TARGET_GITHUB_TOKEN \
     --ghes_api_url "https://github.example.com/api/v3" --skip-ssl-verification
   ```

### Using AWS S3 Storage for Large Migrations

For large repositories, AWS S3 storage can improve performance:

```bash
# Set AWS credentials as environment variables (optional)
export AWS_ACCESS_KEY_ID=your_aws_access_key
export AWS_SECRET_ACCESS_KEY=your_aws_secret_key
export AWS_REGION=us-west-2

# Run migration with S3 storage
python util_gei_migration.py -r repos_to_migrate.txt -o migration_output \
  --aws_bucket_name "my-migration-bucket" \
  --aws_region "us-west-2"
```

## Output

The utility generates:

- Detailed log file with timestamp in the specified output directory
- Octoshift logs in the output directory (more detailed when `--enable-octoshift-logs` is used)
- CSV summary file with migration status for each repository
- Terminal output with color-coded status messages

## Error Handling

The script will:

- Validate the repository mapping file format
- Check for the required authentication tokens
- Verify source and target repositories
- Handle target repositories that already exist (when using `--force`)
- Skip invalid repository mappings
- Report detailed error messages for failed migrations
- Exit with non-zero status code if any migrations fail