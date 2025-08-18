"""
Main module for telecommit - Generate commit messages using GitHub CLI and LLM.
Uses gh CLI to get git diff and sends it to an LLM for commit message generation.
"""

import subprocess
import sys
import json
import argparse
import os
import yaml
from pathlib import Path
from typing import Optional
import getpass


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


def create_config_file(config_path: Path) -> dict:
    """Create a new config file by prompting for API key."""
    print("No configuration file found. Setting up telecommit...")
    print(f"Config will be saved to: {config_path}")
    print("\nYou need an Anthropic API key to use telecommit.")
    print("Get one at: https://console.anthropic.com/")
    
    api_key = getpass.getpass("Enter your Anthropic API key: ").strip()
    
    if not api_key:
        print("No API key provided. Exiting.", file=sys.stderr)
        sys.exit(1)
    
    config = {
        'anthropic': {
            'api_key': api_key
        }
    }
    
    # Create config directory if it doesn't exist
    config_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Save config file
    try:
        with open(config_path, 'w') as f:
            yaml.dump(config, f, default_flow_style=False)
        print(f"Configuration saved to {config_path}")
    except Exception as e:
        print(f"Error saving config file: {e}", file=sys.stderr)
        sys.exit(1)
    
    return config


def load_config() -> dict:
    """Load configuration from YAML file."""
    config_path = Path.home() / ".config" / "telecommit" / "config.yaml"
    
    if not config_path.exists():
        return create_config_file(config_path)
    
    try:
        with open(config_path, 'r') as f:
            return yaml.safe_load(f) or {}
    except Exception as e:
        print(f"Error reading config file: {e}", file=sys.stderr)
        return {}


def generate_commit_message_with_anthropic(diff_content: str, status_content: str) -> str:
    """Generate commit message using Anthropic Claude API."""
    try:
        import anthropic
    except ImportError:
        print("Error: anthropic package not installed. Run: pip install anthropic", file=sys.stderr)
        sys.exit(1)
    
    # Try to get API key from config file first, then environment variable
    config = load_config()
    api_key = None
    
    if 'anthropic' in config and 'api_key' in config['anthropic']:
        api_key = config['anthropic']['api_key']
    elif 'ANTHROPIC_API_KEY' in os.environ:
        api_key = os.environ['ANTHROPIC_API_KEY']
    
    if api_key:
        client = anthropic.Anthropic(api_key=api_key)
    else:
        client = anthropic.Anthropic()
    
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
            model="claude-sonnet-4-20250514",
            max_tokens=100,
            messages=[
                {"role": "user", "content": prompt}
            ]
        )
        return message.content[0].text.strip()
    except Exception as e:
        print(f"Error calling Anthropic API: {e}", file=sys.stderr)
        sys.exit(1)


def generate_commit_message_with_openai(diff_content: str, status_content: str) -> str:
    """Generate commit message using OpenAI API."""
    try:
        import openai
    except ImportError:
        print("Error: openai package not installed. Run: pip install openai", file=sys.stderr)
        sys.exit(1)
    
    client = openai.OpenAI()
    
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
            model="gpt-5",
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
        commit_message = generate_commit_message_with_anthropic(diff_content, status_content)
    else:
        commit_message = generate_commit_message_with_openai(diff_content, status_content)
    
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
