# GitHub Utilities

A collection of Python utilities for managing GitHub repositories, teams, and permissions across organizations. These tools are designed to automate common GitHub administrative tasks and make bulk operations easier.

## Table of Contents

1. [Features](#features)
2. [Prerequisites](#prerequisites)
3. [Installation](#installation)
4. [Usage](#usage)
   - [Repository Migration](#repository-migration)
   - [Team Migration](#team-migration)
   - [Team Permission Management](#team-permission-management)
   - [Branch Management](#branch-management)
5. [Environment Variables](#environment-variables)
6. [Notes](#notes)
   - [Security Best Practices](#security-best-practices)
   - [Logging and Error Handling](#logging-and-error-handling)
   - [Migration Best Practices](#migration-best-practices)
7. [Troubleshooting](#troubleshooting)
8. [Contributing](#contributing)
9. [License](#license)

## Features

1. **Repository Migration Utility** (`gh_migration_utility.py`)
   - Migrate repositories between GitHub organizations
   - Transfer repository contents and settings
   - Preserve team permissions and topics
   - Support for custom certificates and GitHub Enterprise instances
   - Support for repository visibility settings (private/internal)
   - Custom branch protection rules
   - Repository description and settings migration
   - Handles large repositories with pagination
   - Preserves commit history and tags

2. **Team Migration Utility** (`gh_team_migration.py`)
   - Migrate teams between GitHub organizations
   - Preserve team settings (description, privacy)
   - Transfer team members with their roles (member/maintainer)
   - Handle organization owners appropriately
   - Generate detailed migration logs and summaries
   - Support for nested team structures
   - Maintains team hierarchies
   - Handles team synchronization conflicts

   ### Features

   - Migrates teams from source to target organization
   - Preserves team roles (maintainer/member)
   - Handles rate limiting automatically
   - Provides detailed logging with color-coded output (INFO, WARNING, ERROR, SUCCESS)
   - Validates user existence and organization membership
   - Skips organization owners during team membership migration
   - Generates migration summary in CSV format

   ### Prerequisites

   - GitHub Personal Access Tokens with appropriate permissions:
     - Source organization token with `read:org` permission
     - Target organization token with `admin:org` permission
   - Users must be members of the target organization before they can be added to teams
   - SSL certificates (if using GitHub Enterprise)

   ### Usage

   ```bash
   python gh_team_migration.py -so "source-org" -to "target-org" -st "SOURCE_TOKEN" -dt "TARGET_TOKEN" [-sc "source.crt" -tc "target.crt"] [-o "output_dir"]
   ```

   ### Parameters

   - `-so, --source-org`: Source organization name
   - `-to, --target-org`: Target organization name
   - `-st, --source-token`: GitHub token for source organization
   - `-dt, --target-token`: GitHub token for target organization
   - `-sc, --source-cert`: (Optional) SSL certificate for source GitHub Enterprise
   - `-tc, --target-cert`: (Optional) SSL certificate for target GitHub Enterprise
   - `-o, --output`: (Optional) Output directory for migration summary

   ### Behavior

   1. **Team Creation**:
      - Creates teams in target organization if they don't exist
      - Preserves existing teams if they already exist

   2. **Member Migration**:
      - Validates user existence on GitHub before migration
      - Checks if users are members of target organization
      - Skips organization owners automatically
      - Preserves member roles (maintainer/member)
      - Handles rate limits gracefully

   3. **Error Handling**:
      - Provides clear error messages for common issues
      - Handles GitHub API rate limits automatically
      - Generates detailed logs with status indicators

   4. **Logging**:
      - INFO: General process information
      - WARNING: Non-critical issues (e.g., user not in org)
      - ERROR: Critical issues that need attention
      - SUCCESS: Successful operations

   ### Common Issues and Solutions

   1. **User Not Found**:
      - Ensure the user exists on GitHub
      - Check if username is spelled correctly

   2. **Cannot Add User to Team**:
      - Verify user is a member of the target organization
      - Ensure user has accepted the organization invitation
      - Check if user is an organization owner (will be skipped)

   3. **Rate Limit Exceeded**:
      - Script will automatically wait for rate limit reset
      - No action needed

   ### Output

   The script generates a CSV file containing:
   - Team name
   - Migration status
   - Error messages (if any)
   - Timestamp

   ### Best Practices

   1. **Before Migration**:
      - Ensure users are members of target organization
      - Verify source and target tokens have correct permissions
      - Test with a small team first

   2. **During Migration**:
      - Monitor the colored output for any warnings or errors
      - Check if users need to accept organization invitations

   3. **After Migration**:
      - Review the migration summary CSV
      - Verify team memberships in target organization
      - Check team permissions are correctly set

3. **Team Permission Utility** (`gh_util_add_team_permission.py`)
   - Manage team roles and permissions
   - Support for bulk permission updates
   - Flexible permission levels (admin, maintain, write, triage, read)
   - Validates existing permissions
   - Handles permission inheritance
   - Supports repository-specific overrides

4. **Branch Management Utility** (`gh_util_branch_rename.py`)
   - Rename branches across repositories
   - Update default branch settings
   - Support for bulk branch operations
   - Preserve branch protection rules
   - Updates pull request targets
   - Handles branch dependencies
   - Updates workflow files

## Prerequisites

1. Python 3.9 or later
2. Required Python packages (install via `pip install -r requirements.txt`):
   ```
   requests>=2.33.0
   PyGithub>=2.5.0
   cryptography>=44.0.0
   cffi>=1.17.1
   PyJWT>=2.10.0
   PyNaCl>=1.5.0
   urllib3>=2.2.3
   colorama>=0.4.6
   pandas>=2.2.0
   ```
3. GitHub Personal Access Tokens with appropriate scopes:
   - For classic tokens:
     - `repo` (Full control of repositories)
     - `admin:org` (Full control of orgs and teams)
     - `delete_repo` (Delete repositories)
     - `workflow` (Update workflow files)
   - For fine-grained tokens (recommended):
     - Repository permissions: Read and write for Administration, Code, Commit statuses, and Workflows
     - Organization permissions: Read and write for Members and Teams

## Installation

1. Clone this repository:
   ```bash
   git clone https://github.com/your-org/github-utilities.git
   cd github-utilities
   ```

2. Create a virtual environment (recommended):
   ```bash
   python -m venv venv
   # On Windows
   venv\Scripts\activate
   # On macOS/Linux
   source venv/bin/activate
   ```

3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

4. Verify installation:
   ```bash
   python -c "import requests, github, cryptography, colorama, pandas"
   ```

5. Set up your GitHub tokens:
   ```bash
   # On Windows
   set SOURCE_TOKEN=your_source_github_token
   set TARGET_TOKEN=your_target_github_token
   
   # On macOS/Linux
   export SOURCE_TOKEN=your_source_github_token
   export TARGET_TOKEN=your_target_github_token
   ```

## Usage

### Repository Migration

The Repository Migration Utility (`gh_migration_utility.py`) allows you to migrate repositories between GitHub organizations with configurable settings for visibility, team permissions, and topic preservation.

#### Basic Usage

```bash
python gh_migration_utility.py -r "path/to/repo_list.txt" -st "SOURCE_TOKEN" -dt "TARGET_TOKEN" -o "output_directory"
```

#### Parameters

- `-r, --repos-file`: Path to file containing repository mapping (format: `source-org/repo-name::target-org/repo-name`)
- `-st, --source-token-env`: Environment variable name containing source GitHub token (default: SOURCE_TOKEN)
- `-dt, --target-token-env`: Environment variable name containing target GitHub token (default: TARGET_TOKEN)
- `-o, --output-dir`: Output directory for cloned repositories and logs
- `-sc, --source-cert-path`: (Optional) Path to SSL certificate for source GitHub Enterprise
- `-tc, --target-cert-path`: (Optional) Path to SSL certificate for target GitHub Enterprise
- `-p, --properties-file`: (Optional) Path to properties ruleset file for custom repository settings

#### Features

1. **Visibility Mapping**
   - Configurable mapping between source and target repository visibility
   - Default mapping: private→private, internal→internal, public→internal
   - Can be customized by modifying the `VISIBILITY_MAPPING` dictionary

2. **Authentication**
   - Supports token-based authentication for private repository access
   - Automatically adds authentication tokens to clone URLs
   - Resolves "Repository not found" errors during migration

3. **Team Management**
   - Optional team addition to repositories
   - Can be disabled by setting `GH_COMMON_TEAM_NAME` to empty string

4. **Topic Handling**
   - Preserves existing repository topics
   - Optional addition of common topics
   - Can be disabled by setting `GH_COMMOM_TOPIC_NAMES` to empty string

5. **SSL Verification**
   - Flexible SSL verification options
   - Can use certificate paths or disable verification entirely
   - Helpful for internal GitHub Enterprise instances

#### Repository List Format

The repository list file should contain one repository mapping per line in the format:
```
source-org/repo-name::target-org/repo-name
```

Example:
```
source-org-test/java_repo_1::destination-org-test/java_repo_1
source-org-test/test_python_1::destination-org-test/test_python_1
```

#### Example Workflow

1. Create an input file (e.g., `repo_test.txt`) with repository mappings:
   ```
   # Format: source-org/repo::target-org/repo
   source-org/repo1::target-org/repo1
   source-org/repo2::target-org/repo2
   ```

2. Set up environment variables for GitHub tokens or prepare to pass them as parameters:
   ```bash
   export SOURCE_TOKEN=your_GH_SOURCE_TOKEN
   export TARGET_TOKEN=your_target_github_token
   ```

3. Run the repository migration script:
   ```bash
   # Using environment variables
   python scripts/gh_migration_utility.py \
     -r in/repo_test.txt \
     -o output \
   
   # Or specifying token environment variable names
   python scripts/gh_migration_utility.py \
     -r in/repo_test.txt \
     -st SOURCE_TOKEN \
     -dt TARGET_TOKEN \
     -o output \
   
   # With optional SSL certificates
   python scripts/gh_migration_utility.py \
     -r in/repo_test.txt \
     -st SOURCE_TOKEN \
     -dt TARGET_TOKEN \
     -sc path/to/source_cert.crt \
     -tc path/to/target_cert.crt \
     -o output
   
   # With properties ruleset file
   python scripts/gh_migration_utility.py \
     -r in/repo_test.txt \
     -st SOURCE_TOKEN \
     -dt TARGET_TOKEN \
     -p path/to/properties_ruleset.txt \
     -o output
   ```

#### SSL Verification Options

The repository migration utility now supports flexible SSL verification options:

1. **With Certificate Paths**
   - Provide paths to SSL certificates using `-sc` and `-tc` parameters
   - This is the most secure option for GitHub Enterprise instances

2. **Without Certificate Paths**
   - If certificate paths are not provided, SSL verification will be disabled
   - This is useful for testing or when certificates are not available
   - You will see SSL verification warnings in the logs, but the script will function normally

#### Configuration Options

The script includes several configurable options that can be modified in the code:

1. **Visibility Mapping**
   - `VISIBILITY_MAPPING` dictionary controls how repository visibility is translated
   - Default: private→private, internal→internal, public→internal
   - Modify this to enforce your organization's visibility policies

2. **Team Management**
   - `GH_COMMON_TEAM_NAME`: Set to a team name to add that team to all migrated repositories
   - Set to empty string to disable team management

3. **Topic Management**
   - `GH_COMMOM_TOPIC_NAMES`: Set to topic names to add those topics to all migrated repositories
   - Set to empty string to disable common topic addition

4. **Default Branch**
   - `TARGET_DEFAULT_BRANCH_NAME`: Set to a branch name to use as default in target repositories
   - If empty, the script will use the source repository's default branch

### Team Migration

Run the team migration script to transfer teams and their members:
```bash
python scripts/gh_team_migration.py \
  -so source-org \
  -to target-org \
  -st SOURCE_TOKEN_ENV \
  -dt TARGET_TOKEN_ENV \
  -sc path/to/source_cert.crt \
  -tc path/to/target_cert.crt \
  -o output
```

Optional parameters:
- `-t TEAM1,TEAM2`: Migrate specific teams only
- `-o output_folder`: Specify output folder for logs (default: ./output)
- `-d`: Dry run mode (validate without making changes)
- `-v`: Verbose output for debugging

### Team Permission Management

Manage team permissions across repositories:
```bash
python scripts/gh_util_add_team_permission.py \
  -r input/teams.csv \
  -t GH_TOKEN_ENV \
  -c path/to/cert.crt \
  -o output
```

Input file format (`teams.csv`):
```
# Format: org/repo;team1=permission1,team2=permission2
org/repo;team1=admin,team2=write
org/repo2;team3=maintain

# Available permissions:
# - admin: Full access
# - maintain: Maintain access without security options
# - write: Read/write access
# - triage: Read/triage access
# - read: Read-only access
```

### Branch Management

Rename branches and update default branch settings:
```bash
python scripts/gh_util_branch_rename.py \
  -r input/branches.csv \
  -t GH_TOKEN_ENV \
  -c path/to/cert.crt \
  -o output
```

Input file format (`branches.csv`):
```
# Format: org/repo;old_branch=new_branch;default_branch
org/repo;master=main;main
org/repo2;develop=development;development

# Notes:
# - Leave default_branch empty to keep current default
# - Use comma for multiple branch renames
# - Example: org/repo;master=main,dev=develop;main
```

## Environment Variables

Configure these environment variables:

1. **GitHub Tokens**:
   - Source token (e.g., `GH_SOURCE_TOKEN`)
   - Target token (e.g., `GH_TARGET_TOKEN`)

2. **Certificate Paths** (for GitHub Enterprise):
   - Source certificate path
   - Target certificate path

Example PowerShell setup:
```powershell
# Set tokens
$env:GH_SOURCE_TOKEN = "your_source_token"
$env:GH_TARGET_TOKEN = "your_target_token"

# Set cert paths (if using GitHub Enterprise)
$env:SOURCE_CERT_PATH = "C:\certs\source.crt"
$env:TARGET_CERT_PATH = "C:\certs\target.crt"
```

## Notes

### Security Best Practices
- Store GitHub tokens securely using environment variables
- Never commit tokens to version control
- Use certificates for GitHub Enterprise instances
- Ensure tokens have required scopes
- Regularly rotate tokens
- Use organization-wide settings for consistent security
- Implement IP allowlists if available
- Monitor token usage and audit logs
- Use fine-grained tokens when possible

### Logging and Error Handling
- All utilities generate detailed logs in the output directory
- Migration status CSV files track progress
- Comprehensive error handling with detailed messages
- Input validation and network error handling
- Rate limit handling and automatic retries
- Structured logging format for easy parsing
- Error categorization and reporting
- Automatic log rotation

### Migration Best Practices
- Test migrations with a small subset first
- Verify team permissions after migration
- Keep track of migration logs for auditing
- Ensure proper network access to GitHub instances
- Back up important data before migration
- Plan for rollback scenarios
- Consider rate limits when migrating large repositories
- Schedule migrations during off-peak hours
- Document all migration decisions
- Communicate changes to affected teams
- Validate results after migration
- Monitor system resources during migration

## Troubleshooting

### Common Issues

1. **Rate Limit Exceeded**
   - Error: `API rate limit exceeded`
   - Solution: Wait for rate limit reset or use a token with higher limits
   - Prevention: Use conditional requests, implement rate limiting

2. **Permission Denied**
   - Error: `404 Not Found` or `403 Forbidden`
   - Solution: Verify token scopes and permissions
   - Check: `curl -H "Authorization: token YOUR_TOKEN" https://api.github.com/user`

3. **Certificate Issues**
   - Error: `SSL: CERTIFICATE_VERIFY_FAILED`
   - Solution: Verify certificate path and validity
   - Check: `openssl verify -CAfile path/to/cert.crt`

4. **Network Problems**
   - Error: `Connection refused` or timeouts
   - Solution: Check network connectivity and proxy settings
   - Use: `-v` flag for verbose output

5. **Input File Format**
   - Error: `Invalid input format`
   - Solution: Verify input file follows correct format
   - Use: Sample templates provided above

### Debug Mode

Add `-v` or `--verbose` flag for detailed logging:
```bash
python script.py -v [other_options]
```

### Getting Help

Run any script with `-h` for help:
```bash
python script.py -h
```

## Contributing

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/amazing-feature`)
3. Commit your changes (`git commit -m 'Add amazing feature'`)
4. Push to the branch (`git push origin feature/amazing-feature`)
5. Open a Pull Request

### Development Setup

1. Set up pre-commit hooks:
   ```bash
   pip install pre-commit
   pre-commit install
   ```

2. Run tests:
   ```bash
   python -m pytest tests/
   ```

## License

[Insert your license information here]
