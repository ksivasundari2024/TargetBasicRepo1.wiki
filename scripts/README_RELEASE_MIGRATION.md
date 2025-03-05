# GitHub Release Migration Utility

This utility migrates all releases from source GitHub repositories to target GitHub repositories. It preserves release metadata such as name, body, tag name, draft status, and prerelease status. It also downloads and re-uploads any release assets.

## Features

- Migrates all releases from source repositories to target repositories
- Preserves release metadata (title, body, tag name, draft status, prerelease status)
- Migrates release assets with their original names and content types
- Skips releases that already exist in the target repository
- Generates detailed logs and migration summaries
- Works with both GitHub Enterprise Server (GHES) and GitHub Enterprise Cloud (GHEC)

## Prerequisites

- Python 3.6+
- PyGithub library (`pip install PyGithub`)
- Requests library (`pip install requests`)
- GitHub Personal Access Tokens with appropriate permissions:
  - For source repositories: `repo` scope
  - For target repositories: `repo` scope

## Installation

1. Ensure you have Python 3.6+ installed
2. Install required dependencies:
   ```
   pip install PyGithub requests
   ```
3. Set environment variables for your GitHub tokens:
   ```
   export SOURCE_GITHUB_TOKEN=your_source_token_here
   export TARGET_GITHUB_TOKEN=your_target_token_here
   ```

## Usage

```
python gh_release_migration.py -r <repo_file> -o <output_folder> -st <source_token_env> -dt <target_token_env> [-sc <source_cert_path>] [-tc <target_cert_path>]
```

### Arguments

- `-r, --repo_file`: Path to the file containing repository mappings (source::target format)
- `-o, --output_folder`: Path to the folder where logs will be saved
- `-st, --source_token_env`: Environment variable name for the source GitHub token
- `-dt, --target_token_env`: Environment variable name for the target GitHub token
- `-sc, --source_cert_path`: Optional path to the source GitHub certificate (for self-signed certs)
- `-tc, --target_cert_path`: Optional path to the target GitHub certificate (for self-signed certs)

### Input File Format

The input file should contain repository mappings in the following format:
```
source_org/source_repo::target_org/target_repo
```

Example:
```
original-org/repo-one::new-org/repo-one
original-org/repo-two::new-org/repo-two
```

## Example

```bash
# Set environment variables for GitHub tokens
export SOURCE_GITHUB_TOKEN=ghp_your_source_token_here
export TARGET_GITHUB_TOKEN=ghp_your_target_token_here

# Run the migration utility
python gh_release_migration.py -r ./input/repos_to_migrate.txt -o ./output -st SOURCE_GITHUB_TOKEN -dt TARGET_GITHUB_TOKEN
```

## Output

The utility generates two output files in the specified output folder:

1. `RELEASE_LOG_<input_filename>_<timestamp>.log`: Detailed log of the migration process
2. `RELEASE_STATUS_<input_filename>_<timestamp>.csv`: Summary of migration results with the following columns:
   - `source_github_repo_name`: Source repository name
   - `target_github_repo_name`: Target repository name
   - `total_releases`: Total number of releases in the source repository
   - `migrated_releases`: Number of successfully migrated releases
   - `failed_releases`: Number of failed release migrations
   - `migration_status`: Overall migration status (success, partial, failed)

## Integration with Existing Migration Workflow

This utility is designed to be used after running the main GitHub repository migration utility (`gh_migration_utility.py`). The main utility migrates the repository code, branches, and tags, while this utility migrates the GitHub Releases that are associated with those tags.

Recommended workflow:

1. Run `gh_migration_utility.py` to migrate repositories, branches, and tags
2. Run `gh_release_migration.py` to migrate releases associated with those tags

## Troubleshooting

### Common Issues

1. **"Repository not found" errors**:
   - Ensure the GitHub tokens have appropriate permissions
   - Verify that the repository names in the input file are correct
   - Check if the repositories exist in the source and target GitHub instances

2. **SSL Certificate Errors**:
   - Use the `-sc` and `-tc` options to specify certificate paths for self-signed certificates
   - Alternatively, set the environment variable `PYTHONHTTPSVERIFY=0` (not recommended for production)

3. **Rate Limiting**:
   - GitHub API has rate limits. If you encounter rate limit errors, wait and try again later
   - Consider using a token with higher rate limits or implementing rate limit handling

### Logs

Check the log file in the output directory for detailed information about the migration process, including any errors encountered.

## License

This utility is provided as-is under the MIT License.
