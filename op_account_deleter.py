#!/usr/bin/env python3
"""
1Password account deletion assistant — scan mode.

Iterates a vault, matches items against JustDeleteMe, applies hierarchical
tags and appends the deletion URL to the item notes.

Usage:
  python3 op_account_deleter.py [--vault VAULT ...] [--tag TAG] [--auto] [--dry-run]

Requires:
  - op CLI installed and signed in
  - pip install requests
"""

import argparse
import json
import subprocess
import sys
from urllib.parse import urlparse

import requests

RESET  = "\033[0m"
BOLD   = "\033[1m"
CYAN   = "\033[36m"
GREEN  = "\033[32m"
YELLOW = "\033[33m"
RED    = "\033[31m"
DIM    = "\033[2m"

JDM_DATA_URL = "https://raw.githubusercontent.com/jdm-contrib/jdm/master/_data/sites.json"

DIFFICULTY_COLOR = {
    "easy":       GREEN,
    "medium":     YELLOW,
    "hard":       RED,
    "impossible": RED + BOLD,
}


# ── op CLI helpers ────────────────────────────────────────────────────────────

def op_read(*args) -> str:
    """Run a read-only op command. Captures stdout; lets stderr through for auth prompts."""
    result = subprocess.run(["op", *args], stdout=subprocess.PIPE, text=True)
    if result.returncode != 0:
        sys.exit(1)
    return result.stdout.strip()


def op_write(*args) -> None:
    """Run a write op command. Lets both stdout and stderr through so auth prompts work."""
    result = subprocess.run(["op", *args])
    if result.returncode != 0:
        sys.exit(1)


def get_items(vaults: list[str] | None) -> list[dict]:
    cmd = ["item", "list", "--format=json"]
    if not vaults:
        return json.loads(op_read(*cmd) or "[]")
    # op only honours one --vault flag, so query each separately and dedupe
    seen: set[str] = set()
    items: list[dict] = []
    for vault in vaults:
        for item in json.loads(op_read(*cmd, f"--vault={vault}") or "[]"):
            if item["id"] not in seen:
                seen.add(item["id"])
                items.append(item)
    return items


def get_item_notes(item_id: str) -> str:
    data = json.loads(op_read("item", "get", item_id, "--format=json"))
    for field in data.get("fields", []):
        if field.get("purpose") == "NOTES":
            return field.get("value") or ""
    return ""


def add_tags(item: dict, new_tags: list[str]) -> None:
    existing = item.get("tags") or []
    to_add = [t for t in new_tags if t not in existing]
    if not to_add:
        return
    merged = ",".join(existing + to_add)
    op_write("item", "edit", item["id"], f"--tags={merged}", f"--vault={item['vault']['id']}")


def append_jdm_url(item: dict, jdm_url: str) -> None:
    existing = get_item_notes(item["id"]).rstrip()
    if jdm_url in existing:
        return
    new_notes = f"{existing}\n\nJustDeleteMe: {jdm_url}" if existing else f"JustDeleteMe: {jdm_url}"
    op_write("item", "edit", item["id"], f"notesPlain={new_notes}", f"--vault={item['vault']['id']}")


# ── JustDeleteMe ─────────────────────────────────────────────────────────────

def fetch_jdm() -> dict[str, dict]:
    """Returns domain → JDM entry index."""
    resp = requests.get(JDM_DATA_URL, timeout=15)
    resp.raise_for_status()
    index: dict[str, dict] = {}
    for entry in resp.json():
        for domain in entry.get("domains") or []:
            index[domain.removeprefix("www.").lower()] = entry
    return index


def extract_domain(item: dict) -> str | None:
    urls = item.get("urls") or []
    if not urls:
        return None
    try:
        host = urlparse(urls[0].get("href", "")).hostname or ""
        return host.removeprefix("www.") or None
    except Exception:
        return None


def find_match(item: dict, jdm_index: dict[str, dict]) -> tuple[dict | None, str | None]:
    """Walk from full domain up to apex, return first JDM hit."""
    domain = extract_domain(item)
    if not domain:
        return None, None
    parts = domain.split(".")
    for i in range(len(parts) - 1):
        candidate = ".".join(parts[i:])
        if candidate in jdm_index:
            return jdm_index[candidate], candidate
    return None, None


# ── Display ───────────────────────────────────────────────────────────────────

def difficulty_str(d: str) -> str:
    color = DIFFICULTY_COLOR.get(d.lower(), "")
    return f"{color}{d.capitalize()}{RESET}"


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Match 1Password items against JustDeleteMe and tag them",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
examples:
  # Preview matches without making any changes:
  %(prog)s --dry-run

  # Tag everything across all vaults automatically:
  %(prog)s --tag justdeleteme --auto

  # Interactive tagging scoped to specific vaults:
  %(prog)s --vault Private Family --tag justdeleteme

  # Skip items tagged 'nodelete':
  %(prog)s --tag justdeleteme --skip-tag nodelete --auto
        """,
    )
    parser.add_argument("--vault",   nargs="+", default=None, metavar="VAULT",
                        help="Limit to one or more vaults (omit for all vaults)")
    parser.add_argument("--tag",     default="delete",
                        help="Base tag to apply; difficulty subtag is added automatically (default: delete)")
    parser.add_argument("--skip-tag", default=None, metavar="TAG",
                        help="Skip items that already have this tag (e.g. nodelete)")
    parser.add_argument("--auto",    action="store_true",
                        help="Apply tags and notes without confirmation prompts")
    parser.add_argument("--dry-run", action="store_true",
                        help="Show matches without making any changes")
    args = parser.parse_args()

    print("Fetching JustDeleteMe database...")
    try:
        jdm_index = fetch_jdm()
    except Exception as e:
        print(f"{RED}Failed to fetch JDM data:{RESET} {e}", file=sys.stderr)
        sys.exit(1)
    print(f"Loaded {BOLD}{len(jdm_index)}{RESET} JDM domains.\n")

    vault_label = ", ".join(args.vault) if args.vault else "all vaults"
    print(f"Loading 1Password items from {vault_label}...")
    items = get_items(args.vault)
    print(f"Found {BOLD}{len(items)}{RESET} items. Matching...\n")

    matches = [(item, entry, domain)
               for item in items
               if not (args.skip_tag and args.skip_tag in (item.get("tags") or []))
               for entry, domain in [find_match(item, jdm_index)]
               if entry]

    if not matches:
        print("No matches found.")
        return

    print(f"{BOLD}{GREEN}{len(matches)} matches found:{RESET}\n")

    tagged_count = 0
    for idx, (item, entry, matched_domain) in enumerate(matches, 1):
        title      = item.get("title", "Unknown")
        difficulty = entry.get("difficulty", "unknown")
        notes      = entry.get("notes", "")
        jdm_url    = entry.get("url", "")
        already    = args.tag in (item.get("tags") or [])

        tag_note = f"  {DIM}(already tagged){RESET}" if already else ""
        print(f"  {idx:3}. {BOLD}{title}{RESET} [{matched_domain}]  {difficulty_str(difficulty)}{tag_note}")
        if notes:
            print(f"       {DIM}{notes}{RESET}")
        if jdm_url:
            print(f"       {CYAN}{jdm_url}{RESET}")

        if args.dry_run or already:
            continue

        tags_to_apply = [args.tag, f"{args.tag}/{difficulty}"]

        if args.auto:
            add_tags(item, tags_to_apply)
            if jdm_url:
                append_jdm_url(item, jdm_url)
            print(f"       {GREEN}Tagged '{args.tag}/{difficulty}'{RESET}")
            tagged_count += 1
        else:
            answer = input(f"       Tag as '{args.tag}' + '{args.tag}/{difficulty}'? [y/N/q] ").strip().lower()
            if answer == "q":
                print("\nStopped.")
                break
            if answer == "y":
                add_tags(item, tags_to_apply)
                if jdm_url:
                    append_jdm_url(item, jdm_url)
                print(f"       {GREEN}Tagged.{RESET}")
                tagged_count += 1

    if args.dry_run:
        print(f"\n{DIM}Dry run — no changes made.{RESET}")
    else:
        print(f"\n{GREEN}Done.{RESET} Tagged {tagged_count} item(s) as '{args.tag}'.")


if __name__ == "__main__":
    main()
