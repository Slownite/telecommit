# Telecommit

Generate commit messages using GitHub CLI and LLM.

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

# Use OpenAI instead of Anthropic
telecommit --provider openai

# Generate and commit automatically
telecommit --commit
```

## Configuration

Set your API keys as environment variables:

```bash
# For Anthropic (default)
export ANTHROPIC_API_KEY="your-api-key"

# For OpenAI
export OPENAI_API_KEY="your-api-key"
```

## Requirements

- Git repository
- Python 3.8+
- API key for either Anthropic or OpenAI
