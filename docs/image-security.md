# Image security inventory and policy

This exercise adds a software bill of materials (SBOM) and a vulnerability scan for **one** freshly built v1 image. The image includes Python and OS packages from the base image, not just the application source.

```mermaid
flowchart LR
    Build["Docker build: one image"] --> ID["Local image ID"]
    ID --> Archive["One Docker image archive"]
    Archive --> SBOM["Trivy: CycloneDX inventory"]
    Archive --> Scan["Trivy: vulnerability report"]
    SBOM --> Verify["Validate identity and package entries"]
    Scan --> Verify
    Verify --> Artifact["Upload full reports and identity summary"]
    Artifact --> Policy["Evaluate critical-only CI policy"]
    Policy -->|No critical findings| Pass["CI passes this check"]
    Policy -->|Critical findings| Block["CI fails; reports retained"]
    Policy -->|Invalid input| Error["CI fails; input error"]
```

With Docker, Python 3 (3.11+), Trivy v0.77.0 and Git installed:

```bash
python3 scripts/test-image-security.py -v
python3 scripts/test-image-policy.py -v
bash scripts/scan-image.sh ./image-security-results
python3 scripts/check-image-policy.py ./image-security-results "$(git rev-parse HEAD)"
```

Use a new output directory. In GitHub Actions, download the **image-security** artifact from the Image security inventory and policy run, even if the policy rejects the image. It contains:

- `sbom.cdx.json`: package inventory in CycloneDX format.
- `vulnerabilities.json`: known vulnerabilities and package details from the Trivy database.
- `summary.json`: checked-out Git revision, local image ID, archive/report hashes and finding counts.
- `trivy-version.txt`: scanner and database version information.

The workflow pins the scanner release and archive SHA-256. It exports the locally built image once, then scans the same archive twice. The validator checks the archive's image configuration digest against the local image ID, verifies both reports' embedded image IDs, and requires versioned SBOM components and OS packages. The scan stage records every severity. Scanner, database, report validation and artifact-upload errors fail the job before the policy is evaluated.

## Example CI policy

After the validated artifact is uploaded, the policy checks the report SHA-256, Git revision, image ID and finding counts against the summary. It does not rebuild or rescan an image.

- Exit 0: no CRITICAL findings. Other severities remain in the full report and HIGH findings with a recorded fixed version are counted separately.
- Exit 1: at least one CRITICAL finding, including those with no known fix.
- Exit 2: invalid or missing policy input, never a successful security check.

This is a simple starting policy for the lab, not a production recommendation. Try a stricter policy on the **same report** (also blocks HIGH findings with a recorded fixed version):

```bash
python3 scripts/check-image-policy.py ./image-security-results "$(git rev-parse HEAD)" --block-fixable-high
```

In the [December 26 inventory run](https://github.com/andrey-postolovsky/deploy-rollback-lab/actions/runs/51960519002), Trivy reported 0 CRITICAL and 58 HIGH findings, 5 of them with a recorded fixed version. Evaluating that downloaded report locally gave exit 0 with the starter policy and exit 1 with the stricter policy. These counts describe that run only.

A recorded fixed version is a remediation lead, not proof that upgrading is possible or sufficient. Investigate remaining findings and exceptions before establishing production criteria. Deterministic fixtures exercise pass, block and input-error exit codes independently of database updates.

**Scope:** the CI check fails on rejection, but no deployment job or required merge check depends on it yet. This does not scan every image in the rollback drills, certify an image as safe, or gate a deployed artifact. The base image tag and vulnerability database can change, so findings are a snapshot.

Interview takeaway: an SBOM tells you what is inside an image; a vulnerability scan finds known issues; a policy decides which findings fail CI. Keeping the original report makes rejected builds diagnosable.

References: [Trivy SBOM](https://trivy.dev/docs/latest/guide/supply-chain/sbom/) · [Trivy image CLI](https://trivy.dev/docs/latest/guide/references/configuration/cli/trivy_image/).
