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
   - [Release Migration](#release-migration)
   - [Issues Migration](#issues-migration)
   - [Environment Migration](#environment-migration)
   - [Variables and Secrets Migration](#variables-and-secrets-migration)
   - [Wiki Migration](#wiki-migration)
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
   - Enhanced support for large file migration from GHES to GHEC
   - Configurable Git buffer sizes and timeouts for large repositories

2. **Team Migration Utility** (`gh_team_migration.py`)
   - Migrate teams between GitHub organizations
   - Preserve team settings (description, privacy)
   - Transfer team members with their roles (member/maintainer)
   - Handle organization owners appropriately
   - Generate detailed migration logs and summaries
   - Support for nested team structures
   - Maintains team hierarchies
   - Handles team synchronization conflicts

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

5. **Release Migration Utility** (`gh_release_migration.py`)
   - Migrate releases between repositories
   - Preserve release metadata (title, description, tag, etc.)
   - Transfer release assets with proper content types
   - Support for force migration to overwrite existing releases
   - Robust asset migration with retry mechanisms
   - Fallback to generic content type when original fails
   - Windows-specific handling for "file in use" errors
   - Detailed logging and error handling

6. **Issues Migration Utility** (`gh_issues_migration.py`)
   - Migrate issues between repositories
   - Preserve issue metadata (title, description, labels, etc.)
   - Transfer issue comments
   - Note original assignees in issue descriptions
   - Create labels in target repository if they don't exist
   - Detailed migration summary with success/failure counts

7. **Pull Request Migration Utility** (`gh_pr_migration.py`)
   - Migrate pull requests between repositories
   - Preserve PR metadata and descriptions
   - Transfer PR comments and review history
   - Handle PR state (open, closed, merged)

8. **Branch Protection Migration** (`gh_branch_protection_migration.py`)
   - Migrate branch protection rules between repositories
   - Preserve required status checks
   - Transfer review requirements
   - Maintain code owner settings

9. **Environment Migration Utility** (`gh_environment_migration.py`)
   - Migrate GitHub repository environments
   - Transfer environment variables and secrets
   - Preserve deployment protection rules
   - Support for wait timers, required reviewers, and branch policies

10. **Variables and Secrets Migration** (`gh_variable_secret_migration.py`)
    - Migrate repository variables between repositories
    - Transfer repository secrets (Actions, Codespaces, Dependabot)
    - Secure handling of sensitive data
    - Support for different secret types

11. **Wiki Migration Utility** (`gh_wiki_migration.py`)
    - Migrate wiki content between repositories
    - Clone wiki repositories and transfer all pages
    - Preserve wiki history and formatting
    - Enable wiki in target repository if needed

12. **Organization Ruleset Migration** (`gh_org_ruleset_migration.py`)
    - Migrate organization-level rulesets
    - Transfer repository ruleset configurations
    - Preserve branch protection settings at org level

13. **Organization Webhook Migration** (`gh_ent_org_webhook_migration.py`)
    - Migrate webhooks from one organization to another
    - Preserve webhook configurations and secrets
    - Support for different webhook types

14. **Post-Migration Reporting** (`gh_post_migration_report.py`)
    - Generate comprehensive migration reports
    - Track success and failure rates
    - Identify issues requiring manual intervention

15. **Description Migration Utility** (`gh_util_desc_migration.py`)
    - Migrate repository descriptions
    - Add migration timestamps to descriptions
    - Preserve existing description content

16. **Gist Migration Utility** (`gh_util_gist_migration.py`)
    - Migrate gists between GitHub accounts
    - Preserve gist content and descriptions
    - Support for public and secret gists

17. **Properties Ruleset Utility** (`gh_util_properties_ruleset.py`)
    - Configure repository property rulesets
    - Apply consistent property settings across repositories
    - Support for bulk ruleset operations

18. **Settings Manager Utility** (`gh_util_settings_manager.py`)
    - Manage repository settings in bulk
    - Configure visibility, merge options, and more
    - Apply consistent settings across multiple repositories

19. **Team Migration with IDP Group Mapping** (`gh_team_migration_idp_group_map.py`)
    - Migrate teams with Identity Provider group mappings
    - Preserve team-to-IDP group connections
    - Support for enterprise identity management integration

20. **Git Token Check Utility** (`git_token_check.py`)
    - Validate GitHub token permissions
    - Check token scopes and access levels
    - Verify token validity for specific operations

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

The repository migration utility supports migrating repositories between GitHub organizations, including all branches, tags, and settings.

```bash
python scripts/gh_migration_utility.py -r <repo_file> -o <output_folder> -st <source_token_env> -dt <target_token_env> [-sc <source_cert> -tc <target_cert>]
```

#### Large File Migration Support

For repositories with large files, the migration utility now includes enhanced support:

```bash
python scripts/gh_migration_utility.py -r <repo_file> -o <output_folder> -st <source_token_env> -dt <target_token_env> --large-file-threshold 200 --chunk-size 100 --max-retries 5
```

- `--large-file-threshold`: Size threshold in MB to consider a repository as having large files (default: 100MB)
- `--chunk-size`: Chunk size in MB for large file transfers (default: 50MB)
- `--max-retries`: Maximum number of retries for failed transfers (default: 3)

### Team Migration

```bash
python scripts/gh_team_migration.py -so <source_org> -to <target_org> -st <source_token_env> -dt <target_token_env> [-sc <source_cert> -tc <target_cert>] [-o <output_dir>]
```

### Team Permission Management

```bash
python scripts/gh_util_add_team_permission.py -r <repo_file> -t <team_name> -p <permission_level> -dt <token_env> [-tc <target_cert>] [-o <output_dir>]
```

### Branch Management

```bash
python scripts/gh_util_branch_rename.py -r <repo_file> -ob <old_branch> -nb <new_branch> -dt <token_env> [-tc <target_cert>] [-o <output_dir>]
```

### Release Migration

```bash
python scripts/gh_release_migration.py -r <repo_file> -o <output_dir> -st <source_token_env> -dt <target_token_env> [-sc <source_cert> -tc <target_cert>] [-f]
```

- `-f, --force`: Force overwrite of existing releases in target repository

### Issues Migration

```bash
python scripts/gh_issues_migration.py -r <repo_file> -o <output_dir> -st <source_token_env> -dt <target_token_env> [-sc <source_cert> -tc <target_cert>]
```

### Environment Migration

```bash
python scripts/gh_environment_migration.py -i <input_file> -st <source_token_env> -dt <target_token_env> [-sc <source_cert> -tc <target_cert>] [-o <output_dir>]
```

### Variables and Secrets Migration

```bash
python scripts/gh_variable_secret_migration.py -r <repo_file> -o <output_dir> -st <source_token_env> -dt <target_token_env> [-sc <source_cert> -tc <target_cert>] [--variables] [--secrets] [--codespaces-secrets] [--dependabot-secrets]
```

### Wiki Migration

```bash
python scripts/gh_wiki_migration.py -r <repo_file> -o <output_dir> -st <source_token_env> -dt <target_token_env> [-sc <source_cert> -tc <target_cert>]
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

## Recent Enhancements

### GitHub Release Migration Improvements

The GitHub Release Migration Script has been enhanced with the following features:

1. **Robust Asset Migration**:
   - Added retry mechanism for asset uploads (3 attempts)
   - Added fallback to generic content type when original content type fails
   - Better error handling with detailed error messages
   - Added file size checks to avoid uploading empty files

2. **Force Migration Option**:
   - Added functionality to delete existing releases in target repository when force flag is used
   - Properly handles tag name conflicts

3. **Improved Error Handling**:
   - Better exception handling throughout the script
   - Detailed logging of error types and messages
   - Added handling for AssertionError during asset uploads

4. **File Management**:
   - Added Windows-specific handling for "file in use" errors
   - Scheduled files for deletion on reboot when they can't be deleted immediately
   - Better temporary file cleanup

5. **Code Organization**:
   - Moved asset migration logic to a separate function for better maintainability
   - Improved logging with more detailed information
   - Added more descriptive comments

### Large File Migration Support

The Repository Migration Utility now includes enhanced support for large file migration from GitHub Enterprise Server (GHES) to GitHub Enterprise Cloud (GHEC):

1. **Optimized Git Configuration**:
   - Increased Git buffer sizes for large file transfers
   - Extended timeout settings for long-running operations
   - Configured low-speed limits to prevent connection drops

2. **Two-Phase Clone Process**:
   - Initial shallow clone to quickly get repository structure
   - Full fetch to retrieve complete history and large objects
   - Improved reliability for large repositories

3. **Command-Line Configuration**:
   - Customizable size threshold for large file handling
   - Configurable chunk size for large file transfers
   - Adjustable retry attempts for failed operations

4. **Enhanced Error Handling**:
   - Detailed error logging with decoded error messages
   - Timeout handling for long-running operations
   - Better cleanup procedures for failed migrations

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
