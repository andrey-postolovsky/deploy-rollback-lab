# Scan PR commit history with Gitleaks

A secret scan complements image vulnerability scanning. A password or token in source code may not be present in a container package inventory. This workflow checks the commits introduced by a pull request, including a value added and then removed before review.

```mermaid
flowchart LR
    PR["PR base and head SHAs"] --> Range["Full Git history: base..head"]
    Range --> Scan["Gitleaks default rules"]
    Scan -->|No finding| Pass["CI succeeds"]
    Scan -->|Finding| Fail["CI fails; secret output redacted"]
    Scan -->|Invalid input or scanner error| Fail
```

The CI job installs Gitleaks v8.30.1, verifies the release archive's SHA-256, runs the fixture tests, and scans the actual PR range. It uses the release's default rules and ignores repository-provided Gitleaks allowlists. It does not publish a report containing matched lines. The job fails on findings (exit 42) or invalid inputs/scanner errors (nonzero exit).

## Run locally

Install [Gitleaks v8.30.1](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1), Git and Python 3. In a complete checkout:

```bash
python3 scripts/test-pr-secrets.py -v
bash scripts/scan-pr-secrets.sh . "$(git rev-parse main)" "$(git rev-parse HEAD)"
```

The tests use disposable local repositories with an intentionally fabricated token-shaped value, never a real credential. They cover clean history, a secret removed in a later commit, an old base commit outside the range, a value introduced in a merge commit, an invalid revision, and a repository configuration attempting to suppress detection. The fixture never enters the lab's own Git history.

## Interview takeaway

Scanning only the latest file tree misses a credential that was committed and later deleted. Git history scanning checks the introduced patches. If a real secret is ever exposed, rotate or revoke it promptly; a deletion commit does not undo exposure.

This is a PR CI check, not a required merge check, push protection, or a full audit of existing history. The workflow and script are themselves PR-controlled; a production enforcement design needs protected policy and required checks. Detection is pattern-based and cannot prove that no secret exists. No credentials or external validation services are needed for this drill.
