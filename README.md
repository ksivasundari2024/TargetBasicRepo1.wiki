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
   - [Pull Request Migration](#pull-request-migration)
   - [Environment Migration](#environment-migration)
   - [Variables and Secrets Migration](#variables-and-secrets-migration)
   - [Wiki Migration](#wiki-migration)
   - [GitHub Enterprise Importer](#github-enterprise-importer)
   - [Text Replace Utility](#text-replace-utility)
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
   - Robust asset migration with retry mechanisms (3 attempts)
   - Fallback to generic content type when original fails
   - Better error handling with detailed error messages
   - File size checks to avoid uploading empty files
   - Windows-specific handling for "file in use" errors
   - Scheduled file deletion on reboot when files can't be deleted immediately
   - Better temporary file cleanup

6. **Issues Migration Utility** (`gh_issues_migration.py`)
   - Migrate issues between repositories
   - Preserve issue metadata (title, description, labels, etc.)
   - Transfer issue comments
   - Note original assignees in issue descriptions
   - Create labels in target repository if they don't exist
   - Detailed migration summary with success/failure counts

7. **Pull Request Migration Utility** (`gh_pr_migration.py`)
   - Migrate pull requests between repositories
   - Preserve PR metadata, descriptions, labels, and milestones
   - Transfer PR comments and review history
   - Handle PR state (open, closed, merged)
   - Chronological ordering of PR migrations
   - Automatic branch creation with placeholder commits (default behavior)
   - Automatic branch cleanup for closed PRs to maintain repository cleanliness
   - Force option to update existing PRs with new metadata
   - Modular code organization for better maintainability
   - Support for skipping specific migration aspects (labels, milestones, etc.)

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

21. **GitHub Enterprise Importer Utility** (`util_gei_migration.py`)
    - Wrapper around GitHub's official Enterprise Importer CLI
    - Improved logging with detailed command output information
    - Correct command syntax and parameter handling
    - GHES support with URL parameter and SSL verification options
    - Repository locking controls with --lock-source-repo flag
    - Force option to handle existing target repositories
    - Better authentication management and validation
    - Enhanced error detection and feedback

22. **Text Replace Utility** (`gh_text_replace_utility.py`)
    - Read repository information (with optional base branch) from a file
    - Clone repositories locally
    - Create a new branch from default or specified branch
    - Replace specific text/URL with new text
    - Commit changes to the newly created branch
    - Create pull requests automatically
    - Generate detailed summary of operations

### Text Replace Utility

```bash
python scripts/gh_text_replace_utility.py \
  --token YOUR_GITHUB_TOKEN \
  --repos_file path/to/repos.txt \
  --old_text "old-text-to-replace" \
  --new_text "new-replacement-text" \
  --branch_prefix "text-update-" \
  --output_dir "./output" \
  --file_extensions "js,html,css"
```

The Text Replace Utility allows you to find and replace specific text across multiple repositories, automatically creating branches and pull requests for the changes. This is particularly useful for:
- Updating URLs (such as API endpoints or documentation links)
- Fixing common code issues or deprecated methods
- Standardizing naming conventions across repositories
- Updating dependency references

#### Command Line Arguments

- `--token`: GitHub personal access token or environment variable name containing the token (required)
- `--repos_file`: Path to file containing list of repositories (required)
- `--old_text`: Text to be replaced (required)
- `--new_text`: New text that will replace the old text (required)
- `--branch_prefix`: Prefix for the new branch name (default: 'text-replace-')
- `--commit_msg`: Custom commit message (default: auto-generated based on the text replacement)
- `--pr_title`: Custom PR title (default: auto-generated based on the text replacement)
- `--pr_body`: Custom PR description (default: auto-generated with text replacement details)
- `--output_dir`: Directory for output files (default: './output')
- `--file_extensions`: Comma-separated list of file extensions to process (default: all files)
- `--github_url`: Base GitHub URL (default: 'https://github.com')
- `--github_api_url`: GitHub API URL (default: 'https://api.github.com')

#### Text Search Behavior

- The utility performs literal string matching
- Binary files are automatically skipped during processing
- Search is performed on all text files unless specific extensions are provided

#### Repositories File Format

Simple format with repository URL and optional base branch:
```
https://github.com/username/repo1.git::main
https://github.com/username/repo2.git
```

When the base branch is not specified, the default branch of the repository will be used.

#### Usage Examples

**Example 1: Update API Endpoint**
```bash
python scripts/gh_text_replace_utility.py \
  --token $GH_TOKEN \
  --repos_file frontend-repos.txt \
  --old_text "api.legacy.example.com" \
  --new_text "api.example.com/v2" \
  --file_extensions "js,ts,html" \
  --commit_msg "Update API endpoint to v2" \
  --pr_title "API: Migrate to v2 endpoints"
```

**Example 2: Replace Text in Specific File Types**
```bash
python scripts/gh_text_replace_utility.py \
  --token $GH_TOKEN \
  --repos_file java-repos.txt \
  --old_text "com.example.deprecated" \
  --new_text "com.example.new" \
  --file_extensions "java,xml"
```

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

4. Set up your GitHub tokens as environment variables:
   ```bash
   # On Windows
   set GH_SOURCE_TOKEN=your_source_token
   set GH_TARGET_TOKEN=your_target_token
   
   # On macOS/Linux
   export GH_SOURCE_TOKEN=your_source_token
   export GH_TARGET_TOKEN=your_target_token
   ```

## Usage

### Repository Migration

```bash
python scripts/gh_migration_utility.py -r <repository_file> -st <source_token_env> -dt <target_token_env> [-sapi <source_api_url>] [-tapi <target_api_url>] [-sc <source_cert>] [-tc <target_cert>] [-v <visibility>] [-o <output_dir>]
```

### Team Migration

```bash
python scripts/gh_team_migration.py -r <repo_file> -st <source_token_env> -dt <target_token_env> [-sapi <source_api_url>] [-tapi <target_api_url>] [-sc <source_cert>] [-tc <target_cert>] [-o <output_dir>]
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
python scripts/gh_release_migration.py -r <releases_file> -st <source_token_env> -dt <target_token_env> [-sapi <source_api_url>] [-tapi <target_api_url>] [-sc <source_cert>] [-tc <target_cert>] [-o <output_dir>] [-f] [--skip_downloads]
```

The Release Migration utility now features:
- Robust asset migration with retry mechanisms
- Fallback to generic content types for uploads
- Improved file handling for Windows environments
- Better error detection and reporting

### Issues Migration

```bash
python scripts/gh_issues_migration.py -r <issues_file> -st <source_token_env> -dt <target_token_env> [-sapi <source_api_url>] [-tapi <target_api_url>] [-sc <source_cert>] [-tc <target_cert>] [-o <output_dir>]
```

### Pull Request Migration

```bash
python scripts/gh_pr_migration.py -r <pr_file> -st <source_token_env> -dt <target_token_env> [-sapi <source_api_url>] [-tapi <target_api_url>] [-sc <source_cert>] [-tc <target_cert>] [-o <output_dir>] [-f] [--skip_create_missing_branches] [--skip_labels] [--skip_milestones] [--skip_open_prs] [--skip_closed_prs]
```

The Pull Request Migration utility now includes:
- Automatic branch creation with placeholder commits (default behavior)
- Branch deletion after closed PR migration for repository cleanliness
- Force option to update existing PRs with new metadata
- Ability to skip specific aspects of migration (labels, milestones, etc.)
- Chronological ordering of PR migrations by closing date
- Modular code organization for better maintainability

### Environment Migration

```bash
python scripts/gh_environment_migration.py -r <env_file> -st <source_token_env> -dt <target_token_env> [-sapi <source_api_url>] [-tapi <target_api_url>] [-sc <source_cert>] [-tc <target_cert>] [-o <output_dir>]
```

### Variables and Secrets Migration

```bash
python scripts/gh_variable_secret_migration.py -r <vars_file> -st <source_token_env> -dt <target_token_env> [-sapi <source_api_url>] [-tapi <target_api_url>] [-sc <source_cert>] [-tc <target_cert>] [-o <output_dir>]
```

### Wiki Migration

```bash
python scripts/gh_wiki_migration.py -r <wiki_file> -st <source_token_env> -dt <target_token_env> [-sapi <source_api_url>] [-tapi <target_api_url>] [-sc <source_cert>] [-tc <target_cert>] [-o <output_dir>]
```

### GitHub Enterprise Importer

```bash
python scripts/util_gei_migration.py -r <repo_file> [-o <output_dir>] [--ghes-url <ghes_url>] [--skip-ssl-verification] [--force] [--lock-source-repo]
```

The GitHub Enterprise Importer utility includes:
- Improved logging with detailed command output
- GHES support with URL parameter and SSL verification options
- Repository locking controls with --lock-source-repo flag
- Force option to handle existing target repositories
- Better authentication management and validation

### Text Replace Utility

```bash
python scripts/gh_text_replace_utility.py \
  --token YOUR_GITHUB_TOKEN \
  --repos_file path/to/repos.txt \
  --old_text "old-text-to-replace" \
  --new_text "new-replacement-text" \
  --branch_prefix "text-update-" \
  --output_dir "./output" \
  --file_extensions "js,html,css"
```

The Text Replace Utility allows you to find and replace specific text across multiple repositories, automatically creating branches and pull requests for the changes. This is particularly useful for:
- Updating URLs (such as API endpoints or documentation links)
- Fixing common code issues or deprecated methods
- Standardizing naming conventions across repositories
- Updating dependency references

#### Command Line Arguments

- `--token`: GitHub personal access token or environment variable name containing the token (required)
- `--repos_file`: Path to file containing list of repositories (required)
- `--old_text`: Text to be replaced (required)
- `--new_text`: New text that will replace the old text (required)
- `--branch_prefix`: Prefix for the new branch name (default: 'text-replace-')
- `--commit_msg`: Custom commit message (default: auto-generated based on the text replacement)
- `--pr_title`: Custom PR title (default: auto-generated based on the text replacement)
- `--pr_body`: Custom PR description (default: auto-generated with text replacement details)
- `--output_dir`: Directory for output files (default: './output')
- `--file_extensions`: Comma-separated list of file extensions to process (default: all files)
- `--github_url`: Base GitHub URL (default: 'https://github.com')
- `--github_api_url`: GitHub API URL (default: 'https://api.github.com')

#### Text Search Behavior

- The utility performs literal string matching
- Binary files are automatically skipped during processing
- Search is performed on all text files unless specific extensions are provided

#### Repositories File Format

Simple format with repository URL and optional base branch:
```
https://github.com/username/repo1.git::main
https://github.com/username/repo2.git
```

When the base branch is not specified, the default branch of the repository will be used.

#### Usage Examples

**Example 1: Update API Endpoint**
```bash
python scripts/gh_text_replace_utility.py \
  --token $GH_TOKEN \
  --repos_file frontend-repos.txt \
  --old_text "api.legacy.example.com" \
  --new_text "api.example.com/v2" \
  --file_extensions "js,ts,html" \
  --commit_msg "Update API endpoint to v2" \
  --pr_title "API: Migrate to v2 endpoints"
```

**Example 2: Replace Text in Specific File Types**
```bash
python scripts/gh_text_replace_utility.py \
  --token $GH_TOKEN \
  --repos_file java-repos.txt \
  --old_text "com.example.deprecated" \
  --new_text "com.example.new" \
  --file_extensions "java,xml"
```

## Environment Variables

The tools expect the following environment variables:

- `GH_SOURCE_TOKEN`: Personal Access Token for source GitHub instance
- `GH_TARGET_TOKEN`: Personal Access Token for target GitHub instance

These environment variable names can be customized using the `-st` and `-dt` arguments.

## Notes

### Security Best Practices

1. **Token Management**: 
   - Store tokens securely
   - Avoid hardcoding tokens in scripts
   - Use environment variables or secure vaults
   - Rotate tokens regularly

2. **Certificate Handling**:
   - For self-signed certificates, provide the certificate path
   - Use the `-sc` and `-tc` arguments to specify certificate paths
   - Be cautious when using `--skip-ssl-verification` as it bypasses SSL validation

### Logging and Error Handling

All utilities include:
- Detailed logging to console and log files
- Comprehensive error handling
- Migration summaries with success/failure counts
- Transaction safety (failures in one item don't affect others)

### Migration Best Practices

1. **Test First**:
   - Always test migrations on a small set of repositories/teams before larger migrations
   - Verify migration success manually before proceeding

2. **Incremental Approach**:
   - Migrate in batches rather than all at once
   - Start with less complex repositories

3. **Validation**:
   - Use the post-migration report tool to verify successful migrations
   - Check for issues requiring manual intervention

## Troubleshooting

Common issues and solutions:

1. **Authentication Failures**:
   - Ensure tokens have necessary scopes and permissions
   - Check if tokens are expired or revoked
   - Verify environment variables are correctly set

2. **SSL Certificate Issues**:
   - Provide correct certificate paths for GHES instances
   - Consider using `--skip-ssl-verification` for testing only

3. **Rate Limiting**:
   - Scripts include built-in rate limit handling
   - For large migrations, consider spreading them out over time

4. **Timeout Errors**:
   - For large repositories/assets, increase timeouts in the configuration

## Contributing

1. Fork the repository
2. Create a feature branch
3. Commit your changes
4. Push to the branch
5. Create a new Pull Request

## License

This project is licensed under the MIT License - see the LICENSE file for details.
