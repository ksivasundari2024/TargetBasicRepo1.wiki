# GitHub Enterprise Importer Migration Utility

This utility script automates repository migrations using GitHub Enterprise Importer (GEI) through the GitHub CLI.

## Prerequisites

- Python 3.6+
- GitHub CLI (gh) installed and configured
- GitHub Personal Access Token with appropriate scopes for GitHub Enterprise Importer

## Features

- Migrate multiple repositories in batch mode from GitHub.com or GitHub Enterprise Server (GHES)
- Configure repository visibility (public, private, internal)
- Queue migrations for later execution or run immediately
- Force migration option to delete existing target repositories
- GHES support with SSL verification options
- Detailed logging including enhanced octoshift logs
- Repository locking control during migration (disabled by default)
- Robust error handling with detailed feedback
- CSV summary report of migration results

## Installation

No additional Python packages are required beyond the standard library.

## Usage

### Basic Usage

```bash
# Set your GitHub Personal Access Token as an environment variable
export GH_PAT=your_github_personal_access_token

# For GitHub.com to GitHub.com migrations
python util_gei_migration.py -r "path/to/repo_list.txt" -o "output_directory"

# For GHES to GitHub.com migrations
export GH_SOURCE_PAT=your_ghes_personal_access_token
python util_gei_migration.py -r "path/to/repo_list.txt" -o "output_directory" --ghes-url "https://github.example.com"
```

### Command Line Arguments

- `-r, --repo_file`: Path to the file containing repository mappings (required)
- `-o, --output_folder`: Path to the folder where migration logs will be saved (default: './output')
- `-v, --visibility`: Default visibility for target repositories [public, private, internal, auto] (default: auto)
- `--no-queue`: Execute migrations immediately instead of queuing them
- `--enable-octoshift-logs`: Enable detailed octoshift logs for debugging
- `--ghes-url`: GitHub Enterprise Server URL for GHES migrations (e.g., https://github.example.com)
- `--skip-ssl-verification`: Skip SSL verification for GHES with self-signed certificates
- `--force`: Force migration even if target repository already exists (will delete existing target repository)
- `--lock-source-repo`: Lock source repository during migration (prevents writes to the source repository)

### Authentication

The script requires GitHub Personal Access Tokens (PATs) for authentication:

- `GH_PAT`: Required for all migrations (target GitHub instance)
- `GH_SOURCE_PAT`: Required for GHES migrations (source GHES instance)
  - When migrating between GitHub.com instances, if `GH_SOURCE_PAT` is not set, the script will use `GH_PAT` for source authentication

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

### GHES to GitHub.com Migration

1. Create a repository mapping file as shown above.

2. Set your Personal Access Tokens:
   ```bash
   export GH_PAT=your_github_personal_access_token
   export GH_SOURCE_PAT=your_ghes_personal_access_token
   ```

3. Run the migration utility:
   ```bash
   python util_gei_migration.py -r repos_to_migrate.txt -o migration_output --ghes-url "https://github.example.com" --skip-ssl-verification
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