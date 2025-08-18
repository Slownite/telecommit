# Telecommit

Generate commit messages using Anthropic Claude.

## Installation

Install using pipx:

```bash
pipx install .
```

Or install from the current directory:

```bash
pip install .
```

## Usage

```bash
# Generate commit message for staged changes
telecommit

# Generate commit message for unstaged changes
telecommit --unstaged

# Generate and commit automatically
telecommit --commit
```

## Configuration

The first time you run `telecommit`, it will prompt you to enter your Anthropic API key and save it to `~/.config/telecommit/config.yaml`.

Alternatively, you can set the API key as an environment variable:

```bash
export ANTHROPIC_API_KEY="your-api-key"
```

## Requirements

- Git repository
- Python 3.8+
- Anthropic API key
