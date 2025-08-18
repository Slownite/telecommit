"""
Main module for telecommit - Generate commit messages using GitHub CLI and LLM.
Uses gh CLI to get git diff and sends it to an LLM for commit message generation.
"""

import subprocess
import sys
import json
import argparse
import os
from typing import Optional

try:
    import yaml
except ImportError:
    print("Error: PyYAML package not installed. Run: pip install pyyaml", file=sys.stderr)
    sys.exit(1)

CONFIG_DIR = os.path.expanduser("~/.config/telecommit")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.yaml")


def load_api_key(provider: str) -> Optional[str]:
    """Load API key from config file."""
    if not os.path.exists(CONFIG_PATH):
        return None
    
    with open(CONFIG_PATH, 'r') as f:
        try:
            config = yaml.safe_load(f)
        except yaml.YAMLError as e:
            print(f"Error reading config file: {e}", file=sys.stderr)
            return None
    
    return config.get(provider, {}).get("api_key")


def save_api_key(provider: str, api_key: str):
    """Save API key to config file."""
    os.makedirs(CONFIG_DIR, exist_ok=True)
    
    config = {}
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, 'r') as f:
            try:
                config = yaml.safe_load(f)
                if config is None:
                    config = {}
            except yaml.YAMLError as e:
                print(f"Error reading config file, creating a new one: {e}", file=sys.stderr)
                config = {}

    if provider not in config:
        config[provider] = {}
    
    config[provider]["api_key"] = api_key
    
    with open(CONFIG_PATH, 'w') as f:
        yaml.dump(config, f)


def run_command(cmd: list[str]) -> tuple[str, str, int]:
    """Run a command and return stdout, stderr, and return code."""
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False
        )
        return result.stdout, result.stderr, result.returncode
    except FileNotFoundError:
        return "", f"Command not found: {cmd[0]}", 1


def get_git_diff(staged: bool = True) -> str:
    """Get git diff using gh CLI or git directly."""
    if staged:
        cmd = ["git", "diff", "--cached"]
    else:
        cmd = ["git", "diff"]
    
    stdout, stderr, returncode = run_command(cmd)
    
    if returncode != 0:
        print(f"Error getting git diff: {stderr}", file=sys.stderr)
        sys.exit(1)
    
    return stdout


def get_git_status() -> str:
    """Get git status for additional context."""
    cmd = ["git", "status", "--porcelain"]
    stdout, stderr, returncode = run_command(cmd)
    
    if returncode != 0:
        print(f"Error getting git status: {stderr}", file=sys.stderr)
        return ""
    
    return stdout


def generate_commit_message_with_anthropic(diff_content: str, status_content: str, api_key: str) -> str:
    """Generate commit message using Anthropic Claude API."""
    try:
        import anthropic
    except ImportError:
        print("Error: anthropic package not installed. Run: pip install anthropic", file=sys.stderr)
        sys.exit(1)
    
    client = anthropic.Anthropic(api_key=api_key)
    
    prompt = f"""Based on the following git diff and status, generate a concise and descriptive commit message.

Git Status:
{status_content}

Git Diff:
{diff_content}

Generate a commit message that:
1. Starts with a verb in present tense (add, fix, update, remove, etc.)
2. Is concise but descriptive
3. Follows conventional commit format if applicable
4. Is under 72 characters for the subject line

Return only the commit message, no additional text."""

    try:
        message = client.messages.create(
            model="claude-3-sonnet-20240229",
            max_tokens=100,
            messages=[
                {"role": "user", "content": prompt}
            ]
        )
        return message.content[0].text.strip()
    except Exception as e:
        print(f"Error calling Anthropic API: {e}", file=sys.stderr)
        sys.exit(1)


def generate_commit_message_with_openai(diff_content: str, status_content: str, api_key: str) -> str:
    """Generate commit message using OpenAI API."""
    try:
        import openai
    except ImportError:
        print("Error: openai package not installed. Run: pip install openai", file=sys.stderr)
        sys.exit(1)
    
    client = openai.OpenAI(api_key=api_key)
    
    prompt = f"""Based on the following git diff and status, generate a concise and descriptive commit message.

Git Status:
{status_content}

Git Diff:
{diff_content}

Generate a commit message that:
1. Starts with a verb in present tense (add, fix, update, remove, etc.)
2. Is concise but descriptive
3. Follows conventional commit format if applicable
4. Is under 72 characters for the subject line

Return only the commit message, no additional text."""

    try:
        response = client.chat.completions.create(
            model="gpt-4",
            messages=[
                {"role": "user", "content": prompt}
            ],
            max_tokens=100,
            temperature=0.3
        )
        return response.choices[0].message.content.strip()
    except Exception as e:
        print(f"Error calling OpenAI API: {e}", file=sys.stderr)
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description="Generate commit messages using LLM")
    parser.add_argument(
        "--provider",
        choices=["anthropic", "openai"],
        default="anthropic",
        help="LLM provider to use (default: anthropic)"
    )
    parser.add_argument(
        "--unstaged",
        action="store_true",
        help="Use unstaged changes instead of staged changes"
    )
    parser.add_argument(
        "--commit",
        action="store_true",
        help="Automatically commit with the generated message"
    )
    
    args = parser.parse_args()
    
    # Get API key
    api_key = load_api_key(args.provider)
    if not api_key:
        api_key = input(f"Enter your {args.provider.capitalize()} API key: ")
        save_api_key(args.provider, api_key)
        print(f"API key saved to {CONFIG_PATH}")

    # Check if we're in a git repository
    stdout, stderr, returncode = run_command(["git", "rev-parse", "--git-dir"])
    if returncode != 0:
        print("Error: Not in a git repository", file=sys.stderr)
        sys.exit(1)
    
    # Get git diff and status
    diff_content = get_git_diff(staged=not args.unstaged)
    status_content = get_git_status()
    
    if not diff_content.strip():
        if args.unstaged:
            print("No unstaged changes found", file=sys.stderr)
        else:
            print("No staged changes found. Use --unstaged for unstaged changes", file=sys.stderr)
        sys.exit(1)
    
    # Generate commit message
    if args.provider == "anthropic":
        commit_message = generate_commit_message_with_anthropic(diff_content, status_content, api_key)
    else:
        commit_message = generate_commit_message_with_openai(diff_content, status_content, api_key)
    
    print(f"Generated commit message: {commit_message}")
    
    # Optionally commit
    if args.commit:
        confirm = input("Commit with this message? (y/N): ")
        if confirm.lower() == 'y':
            cmd = ["git", "commit", "-m", commit_message]
            stdout, stderr, returncode = run_command(cmd)
            if returncode == 0:
                print("Committed successfully!")
            else:
                print(f"Error committing: {stderr}", file=sys.stderr)
                sys.exit(1)


if __name__ == "__main__":
    main()