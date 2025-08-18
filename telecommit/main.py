"""
telecommit_refactor.py

Generate high‑quality commit messages from your git diff using Anthropic or OpenAI.

Fixes:
- Robust API key handling: if the selected provider's key is missing in ~/.config/telecommit/config.yaml
  *or* the respective environment variable, you will be prompted once and the key can be saved.
- Clear, actionable error messages when a key is still unavailable.

Refactors:
- Unified configuration utilities (load/save/ensure_key).
- Single provider-agnostic commit generation flow.
- Smaller, testable helper functions with explicit typing and docstrings.
- Added --model flag (with sensible per‑provider defaults).
- Tidier CLI UX and messages.

Usage examples:
  python telecommit_refactor.py                 # uses default provider (anthropic) on staged changes
  python telecommit_refactor.py --provider openai --unstaged
  python telecommit_refactor.py --provider openai --model gpt-4o-mini --commit
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Dict, Tuple

try:
    import yaml
except Exception:  # pragma: no cover
    print("Error: PyYAML is required. Run: pip install pyyaml", file=sys.stderr)
    sys.exit(1)

CONFIG_PATH = Path.home() / ".config" / "telecommit" / "config.yaml"
PROVIDER_ENV_VARS = {
    "anthropic": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
}
DEFAULT_MODELS = {
    # Use stable, widely available defaults. You can always override with --model.
    "anthropic": "claude-3-5-sonnet-latest",
    "openai": "gpt-4o-mini",
}

PROMPT_TEMPLATE = (
    "Based on the following git diff and status, generate a concise and descriptive commit message.\n\n"
    "Git Status:\n{status}\n\n"
    "Git Diff:\n{diff}\n\n"
    "Generate a commit message that:\n"
    "1. Starts with a verb in present tense (add, fix, update, remove, etc.)\n"
    "2. Is concise but descriptive\n"
    "3. Follows conventional commit format if applicable\n"
    "4. Is under 72 characters for the subject line\n\n"
    "Return only the commit message, no additional text."
)


# -------------------------- Shell / Git helpers -------------------------- #

def run_command(cmd: list[str]) -> Tuple[str, str, int]:
    """Run a command and return stdout, stderr, and return code."""
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return result.stdout, result.stderr, result.returncode
    except FileNotFoundError:
        return "", f"Command not found: {cmd[0]}", 1


def get_git_diff(staged: bool = True) -> str:
    """Return the git diff (staged by default)."""
    cmd = ["git", "diff", "--cached" if staged else ""]
    cmd = [c for c in cmd if c]  # remove empty arg
    stdout, stderr, code = run_command(cmd)
    if code != 0:
        print(f"Error getting git diff: {stderr}", file=sys.stderr)
        sys.exit(1)
    return stdout


def get_git_status() -> str:
    """Return a short porcelain status for context."""
    stdout, stderr, code = run_command(["git", "status", "--porcelain"])
    if code != 0:
        print(f"Error getting git status: {stderr}", file=sys.stderr)
        return ""
    return stdout


# -------------------------- Config utilities ---------------------------- #

def _safe_yaml_load(path: Path) -> Dict:
    if not path.exists():
        return {}
    try:
        with path.open("r") as f:
            data = yaml.safe_load(f) or {}
            if not isinstance(data, dict):
                return {}
            return data
    except Exception as e:  # pragma: no cover
        print(f"Error reading config file: {e}", file=sys.stderr)
        return {}


def _safe_yaml_save(path: Path, data: Dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as f:
        yaml.safe_dump(data, f, default_flow_style=False, sort_keys=True)


def load_config() -> Dict:
    """Load YAML config or return empty dict."""
    return _safe_yaml_load(CONFIG_PATH)


def save_config(config: Dict) -> None:
    """Persist YAML config."""
    _safe_yaml_save(CONFIG_PATH, config)


def ensure_api_key(provider: str, *, allow_prompt: bool = True) -> str:
    """
    Ensure an API key is available for the given provider.

    Order of precedence:
      1) Environment variable (OPENAI_API_KEY / ANTHROPIC_API_KEY)
      2) Key in ~/.config/telecommit/config.yaml
      3) (optional) Interactive prompt to enter and save the key
    """
    provider = provider.lower()
    env_var = PROVIDER_ENV_VARS.get(provider)

    # 1) Environment variable
    if env_var and os.getenv(env_var):
        return os.environ[env_var].strip()

    # 2) Config file
    config = load_config()
    cfg_key = (config.get(provider, {}) or {}).get("api_key")
    if cfg_key:
        return str(cfg_key).strip()

    # 3) Prompt if allowed
    if allow_prompt:
        pretty = provider.capitalize()
        print(f"{pretty} API key not found in env or config.")
        print(
            f"Enter your {pretty} API key (input hidden). Leave blank to abort."
        )
        key = getpass.getpass("API key: ").strip()
        if not key:
            print(
                f"Error: No {pretty} API key provided. Set {env_var} or add it to {CONFIG_PATH}.",
                file=sys.stderr,
            )
            sys.exit(1)

        # Offer to save without extra prompts (streamlined UX)
        config.setdefault(provider, {})["api_key"] = key
        try:
            save_config(config)
            print(f"Saved {pretty} key to {CONFIG_PATH}.")
        except Exception as e:  # pragma: no cover
            print(f"Warning: couldn't save config: {e}", file=sys.stderr)
        return key

    # If we reach here, key unavailable
    print(
        f"Error: Missing API key for provider '{provider}'. Set {env_var} or add to {CONFIG_PATH}.",
        file=sys.stderr,
    )
    sys.exit(1)


# -------------------------- Provider clients ---------------------------- #

def _anthropic_client(api_key: str):
    try:
        import anthropic  # type: ignore
    except ImportError:  # pragma: no cover
        print("Error: anthropic package not installed. Run: pip install anthropic", file=sys.stderr)
        sys.exit(1)
    return anthropic.Anthropic(api_key=api_key)


def _openai_client(api_key: str):
    try:
        from openai import OpenAI  # type: ignore
    except ImportError:  # pragma: no cover
        print("Error: openai package not installed. Run: pip install openai", file=sys.stderr)
        sys.exit(1)
    return OpenAI(api_key=api_key)


# ------------------------ Commit generation ----------------------------- #

def generate_with_anthropic(client, model: str, diff: str, status: str) -> str:
    prompt = PROMPT_TEMPLATE.format(status=status, diff=diff)
    try:
        msg = client.messages.create(
            model=model,
            max_tokens=120,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
        )
        # anthropic python returns a Messages object with content list
        return (msg.content[0].text if msg and msg.content else "").strip()
    except Exception as e:  # pragma: no cover
        print(f"Error calling Anthropic API: {e}", file=sys.stderr)
        sys.exit(1)


def generate_with_openai(client, model: str, diff: str, status: str) -> str:
    prompt = PROMPT_TEMPLATE.format(status=status, diff=diff)
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=120,
            temperature=0.2,
        )
        return (resp.choices[0].message.content or "").strip()
    except Exception as e:  # pragma: no cover
        print(f"Error calling OpenAI API: {e}", file=sys.stderr)
        sys.exit(1)


def generate_commit_message(provider: str, model: str, diff: str, status: str) -> str:
    provider = provider.lower()
    api_key = ensure_api_key(provider)

    if provider == "anthropic":
        client = _anthropic_client(api_key)
        return generate_with_anthropic(client, model, diff, status)
    elif provider == "openai":
        client = _openai_client(api_key)
        return generate_with_openai(client, model, diff, status)
    else:  # pragma: no cover
        print(f"Unsupported provider: {provider}", file=sys.stderr)
        sys.exit(1)


# ------------------------------- CLI ------------------------------------ #

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate commit messages using LLMs")
    parser.add_argument(
        "--provider",
        choices=["anthropic", "openai"],
        default="anthropic",
        help="LLM provider to use (default: anthropic)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Model name to use (overrides the provider default)",
    )
    parser.add_argument(
        "--unstaged",
        action="store_true",
        help="Use unstaged changes instead of staged changes",
    )
    parser.add_argument(
        "--commit",
        action="store_true",
        help="Automatically commit with the generated message",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)

    # Ensure we're in a git repository
    _, _, rc = run_command(["git", "rev-parse", "--git-dir"])
    if rc != 0:
        print("Error: Not in a git repository", file=sys.stderr)
        sys.exit(1)

    # Collect context
    diff = get_git_diff(staged=not args.unstaged)
    status = get_git_status()

    if not diff.strip():
        msg = "No unstaged changes found" if args.unstaged else "No staged changes found. Use --unstaged for unstaged changes"
        print(msg, file=sys.stderr)
        sys.exit(1)

    model = args.model or DEFAULT_MODELS[args.provider]
    commit_message = generate_commit_message(args.provider, model, diff, status)

    print(f"Generated commit message: {commit_message}")

    if args.commit:
        try:
            confirm = input("Commit with this message? (y/N): ")
        except EOFError:
            confirm = "n"
        if confirm.strip().lower() == "y":
            stdout, stderr, code = run_command(["git", "commit", "-m", commit_message])
            if code == 0:
                print("Committed successfully!")
            else:
                print(f"Error committing: {stderr}", file=sys.stderr)
                sys.exit(1)


if __name__ == "__main__":
    main()
