# usmg-capgemini-migration-utilities

## Capgemini Migration Utilities Code Repositories

### Index
1. [Repository Migration Utility (`migration_repo_only.py`)](#1-repository-migration-utility-migration_repo_onlypy)
2. [Branch Utility Script](#2-branch-utility-script)
3. [GitHub Team Role Management Utility](#3-github-team-role-management-utility)

---

### 1. Repository Migration Utility (`migration_repo_only.py`)

This Python script facilitates the migration of repositories from one GitHub organization to another, including branch, tag, and topic management. It also manages GitHub teams, collaborators, and repository descriptions.

#### Prerequisites

##### Software Requirements
- Python 3.8 or later
- The following Python libraries:
  - `PyGithub`
  - `argparse`
  - `logging`
  - Standard Python libraries (`os`, `csv`, `shutil`, `subprocess`, `stat`, `time`, `datetime`)

Install the required libraries by running:
```bash
pip install PyGithub
```

##### Using `requirements.txt` to Install Packages
Example `requirements.txt` file (modify packages as needed):
```
certifi==2024.8.30
cffi==1.17.1
charset-normalizer==3.4.0
cryptography==43.0.3
Deprecated==1.2.14
idna==3.10
pycparser==2.22
PyGithub==2.4.0
PyJWT==2.9.0
PyNaCl==1.5.0
requests==2.32.3
typing_extensions==4.12.2
urllib3==2.2.3
wrapt==1.16.0
```
Install the libraries:
```bash
pip install -r requirements.txt
```

##### Input File Format
The script expects a semicolon (`;`)-delimited input file. Each line in the file should follow this format:
```
<source_repo_name>;<target_repo_name>;<team_topic_name>
```
Example:
```
Source-repo1;Target-repo1_to_be_migrated;team_topic1<,team_topic2>
Source-repo2;Target-repo2_to_be_migrated;team_topic2<,team_topic3>
```

##### Environment Variables
Set the following environment variables:
- `CIGNA_GITHUB_TOKEN`: Token for accessing the source GitHub organization.
- `ZILVERTON_GITHUB_TOKEN`: Token for accessing the target GitHub organization.

##### Certificates Environment Variables
- `CIGNA_CERT_PATH`: Path to the source organization certificate (e.g., `C:/00_Projects/CERTs/CignaA1RootCA.crt`).
- `ZILVERTON_CERT_PATH`: Path to the target organization certificate (e.g., `C:/00_Projects/CERTs/ZscalerRootCA.crt`).

#### Setup
1. Clone or download this repository to your local machine.
2. Ensure the input file is prepared as per the format described above.
3. Update the script with your organization names, base URLs, and certificate paths if needed.

#### Usage

##### Running the Script
Run the script using:
```bash
python migration_repo_only.py -r <path_to_input_file> -o <path_to_output_folder>
```

###### Arguments:
- `-r` or `--repo_file`: Path to the input file containing repository details.
- `-o` or `--output_folder`: Path to the folder where logs and summary files will be saved (default: `./output`).

###### Example:
```bash
python migration_repo_only.py -r ./repos_to_migrate.txt -o ./migration_output
```

##### Outputs
- **Log File**: Captures all actions and errors during the migration.
- **Summary CSV**: Details the migration status for each repository.

#### Key Features
- **Repository Migration**:
  - Clones repositories from the source organization.
  - Pushes branches and tags to the target organization.
- **Team and Collaborator Management**:
  - Adds a specified team with the required permissions.
  - Removes the current user as a collaborator.
- **Branch Management**:
  - Sets a specified branch as the default.
- **Topic Management**:
  - Adds topics to the migrated repository.
- **Description Migration**:
  - Migrates descriptions from the source to the target repository.

#### Error Handling
- Logs errors and skips repositories with issues.

#### Troubleshooting
1. **Environment Variables Not Set**: Ensure `CIGNA_GITHUB_TOKEN` and `ZILVERTON_GITHUB_TOKEN` are set.
2. **Certificate Errors**: Update `CIGNA_CERT_PATH` and `ZILVERTON_CERT_PATH`.
3. **Git Errors**: Ensure `git` is installed and added to the system PATH.

---

### 2. Branch Utility Script

This Python script manages branch renaming and default branch configuration for repositories on GitHub. It processes a list of repositories from an input file, validates SSL certificates, and provides comprehensive logging.

#### Features

- Rename branches in GitHub repositories.
- Set the default branch for repositories.
- SSL certificate validation for secure API interactions.
- Input validation for repository and branch details.
- Comprehensive logging of operations and errors.

#### Prerequisites

##### Software Requirements
- Python 3.8 or later
- Required Python Libraries:
  - `requests`
  - `argparse`
  - `logging`
  - Standard Python libraries (`os`, `datetime`)

Install dependencies:
```bash
pip install requests
```

##### Environment Variables

Set the following environment variables:
- `ZILVERTON_GITHUB_TOKEN`: Personal access token for GitHub API authentication.
- `ZILVERTON_CERT_PATH`: Path to the SSL certificate for GitHub API validation.

##### Input File Format

The script expects a semicolon (`;`)-delimited input file in this format:
```
<repo_name>;<branch_mapping>;<default_branch>
```
- `repo_name`: Full repository name (e.g., `org/repo`).
- `branch_mapping`: Comma-separated list of branch renaming rules (`<old_branch>=<new_branch>`).
- `default_branch`: The branch to set as default.

###### Example:
```
org/repo1;master=main,dev2=develop;main
org/repo2;feature=feature-renamed;develop
```

#### Usage

##### Running the Script
```bash
python branch_utility.py -r <input_file_path> -o <output_folder>
```

###### Arguments:
- `-r` or `--repo_file`: Path to the input file containing repository details.
- `-o` or `--output_folder`: Path to the folder for logs and summary files (default: `./output`).

###### Example Command:
```bash
python branch_utility.py -r ./repos.csv -o ./output
```

##### Outputs
- **Log File**: Captures all actions and errors during the process.
- **Summary CSV**: Reports branch renaming and default branch updates.

#### Key Workflow

1. Load repository details from the input file.
2. Validate repository details and branch mappings.
3. Rename branches using the GitHub API.
4. Set the specified branch as default.
5. Log results for each operation.

#### Troubleshooting
1. **Environment Variables Missing**: Ensure `ZILVERTON_GITHUB_TOKEN` and `ZILVERTON_CERT_PATH` are set.
2. **SSL Errors**: Verify the certificate path.
3. **Malformed Input File**: Check the file format.
4. **Permission Issues**: Ensure the GitHub token has sufficient permissions.

---

### 3. GitHub Team Role Management Utility

This utility automates the process of assigning or updating roles for GitHub teams on repositories. It integrates with the GitHub API and handles tasks like fetching organization teams, checking repository permissions, and assigning roles.

#### Features
- Assign roles (`admin`, `maintain`, `push`, or `pull`) to GitHub teams for repositories.
- Fetch all teams in an organization (supports pagination).
- Check and update team permissions on repositories.
- Handles GitHub API rate limits automatically.
- Logs operations and errors for debugging.

#### Prerequisites

##### Required Environment Variables:
1. `ZILVERTON_GITHUB_TOKEN`: GitHub Personal Access Token with the required scopes (e.g., `admin:org`, `repo`).
2. `ZILVERTON_CERT_PATH`: Path to the SSL certificate for secure API communication (if required).

##### Required Python Libraries:
Install the required libraries using:
```bash
pip install requests
```

#### Usage

##### 1. Input File Format
The input file should be a `CSV` file with the following format:
```
<org_name>/<repo_name>;<team1>=<role1>,<team2>=<role2>
```
- **Example File (`repos.csv`)**:
  ```
  my-org/my-repo1;team1=admin,team2=pull
  my-org/my-repo2;team3=push
  ```

##### 2. Command-Line Arguments
Run the script with the following arguments:
```bash
python script.py -r <path_to_input_file> -o <output_directory>
```
- **Arguments**:
  - `-r` or `--repo_file`: Path to the input CSV file (required).
  - `-o` or `--output_folder`: Path to save log files and summaries (default: `./output`).

##### 3. Example Usage
```bash
python script.py -r repos.csv -o ./output
```

#### How It Works

##### Main Workflow:
1. **Load Input File**: Reads repository and team-role mappings from the input file.
2. **Fetch Teams**: Retrieves all teams in the organization (handles pagination).
3. **Check Permissions**: Verifies if the specified role is already assigned to the team.
4. **Assign or Update Role**: Adds or updates the role for the team on the repository using the GitHub API.
5. **Log Results**: Logs success or error messages for each operation.

##### Log Files:
- **Migration Summary**: Saved in the output directory as `Add_Team_STATUS_<timestamp>.csv`.
- **Detailed Logs**: Saved in the output directory as `LOG_<timestamp>.log`.

#### Example Log Output
**Success Message:**
```
SUCCESS: Assigned 'admin' role to team 'team1' on repository 'my-org/my-repo1'.
```

**Error Message:**
```
ERROR: Team 'team2' does not exist in the organization.
```

#### Error Handling
- **Invalid Repository/Team Format**: Validates input and logs errors for malformed entries.
- **Rate Limit Exceeded**: Automatically retries after sleeping until the reset time.
- **Network Issues**: Logs and raises exceptions for failed API calls.

#### License
This utility is open-source and can be modified to suit your needs.

#### Contact
For issues or feature requests, please contact Capgemini.
