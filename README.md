# op-account-deleter

A command-line utility that scans your 1Password vaults, matches items against the [JustDeleteMe](https://justdeleteme.xyz) database, and tags them with deletion difficulty — making it easy to work through accounts you no longer need.

## What it does

- Fetches the JustDeleteMe database (2,500+ services) and matches it against your 1Password items by domain
- Applies hierarchical tags based on deletion difficulty, e.g. `justdeleteme/easy`, `justdeleteme/hard`
- Appends the direct deletion URL to each matched item's notes field
- Supports interactive confirmation or fully automatic mode

## Requirements

- [1Password CLI](https://developer.1password.com/docs/cli/) (`op`), installed and signed in
- Python 3.10+
- `pip install -r requirements.txt`

## Usage

```bash
# Preview matches without making any changes
python3 op_account_deleter.py --dry-run

# Tag everything across all vaults automatically
python3 op_account_deleter.py --tag justdeleteme --auto

# Interactive tagging scoped to specific vaults
python3 op_account_deleter.py --vault Private Family --tag justdeleteme
```

### Options

| Flag | Description |
|------|-------------|
| `--vault VAULT [VAULT ...]` | Limit to one or more vaults (omit for all vaults) |
| `--tag TAG` | Base tag to apply; difficulty subtag added automatically (default: `delete`) |
| `--auto` | Apply tags and notes without confirmation prompts |
| `--dry-run` | Show matches without making any changes |

### Tags applied

For `--tag justdeleteme`, each matched item receives two tags:

- `justdeleteme` — the base tag for filtering all candidates
- `justdeleteme/easy`, `justdeleteme/hard`, etc. — difficulty from JustDeleteMe

1Password renders these as a collapsible hierarchy, so you can filter by the base tag or drill into a specific difficulty level.

### Notes field

The direct deletion URL from JustDeleteMe is appended to the item's notes:

- If the item has no existing notes: `JustDeleteMe: https://...`
- If the item already has notes: existing content is preserved, and `JustDeleteMe: https://...` is appended after two line breaks

Running the scan twice on the same item is safe — the URL won't be appended again if it's already present.

## Authentication

The script uses the `op` CLI directly and inherits whatever authentication is active in your terminal session. If 1Password needs to re-authenticate (Touch ID or password) during a run, the prompt will appear in your terminal automatically.
