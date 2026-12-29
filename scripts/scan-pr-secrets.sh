#!/usr/bin/env bash
# Scan commits introduced by a PR, including values removed in a later commit.
set -euo pipefail

if [[ $# -ne 3 ]]; then
    echo "Usage: $0 <repository> <base-sha> <head-sha>" >&2
    exit 2
fi
repo=$1
base=$2
head=$3
for revision in "$base" "$head"; do
    if [[ ! "$revision" =~ ^[0-9a-f]{40}$ ]] ||
        ! git -C "$repo" cat-file -e "${revision}^{commit}" 2>/dev/null; then
        echo "Expected a full, locally available commit SHA." >&2
        exit 2
    fi
done
if [[ "$(git -C "$repo" rev-parse --is-shallow-repository)" != false ]]; then
    echo "A complete Git history is required for this scan." >&2
    exit 2
fi

# Use the release's default rules, not a PR-provided allowlist.
config_dir=$(mktemp -d)
trap 'rm -rf "$config_dir"' EXIT
printf 'title = "PR secret scan"\n[extend]\nuseDefault = true\n' > "$config_dir/gitleaks.toml"
touch "$config_dir/.gitleaksignore"

echo "Scanning commits in $base..$head"
gitleaks git --config "$config_dir/gitleaks.toml" \
    --gitleaks-ignore-path "$config_dir/.gitleaksignore" --ignore-gitleaks-allow \
    --log-opts="--diff-merges=first-parent $base..$head" \
    --redact=100 --no-banner --no-color --exit-code=42 "$repo"
