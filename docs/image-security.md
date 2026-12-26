# Image security inventory

This report-only exercise adds a software bill of materials (SBOM) and a vulnerability scan for **one** freshly built v1 image. The image includes Python and OS packages from the base image, not just the application source.

```mermaid
flowchart LR
    Build["Docker build: one image"] --> ID["Local image ID"]
    ID --> Archive["One Docker image archive"]
    Archive --> SBOM["Trivy: CycloneDX inventory"]
    Archive --> Scan["Trivy: vulnerability report"]
    SBOM --> Verify["Validate identity and package entries"]
    Scan --> Verify
    Verify --> Artifact["Git revision, image ID, report hashes and counts"]
```

With Docker, Python 3 (3.11+), Trivy v0.77.0 and Git installed:

```bash
python3 scripts/test-image-security.py -v
bash scripts/scan-image.sh ./image-security-results
```

Use a new output directory. In GitHub Actions, download the **image-security** artifact from the completed Image security inventory run. It contains:

- `sbom.cdx.json`: package inventory in CycloneDX format.
- `vulnerabilities.json`: known vulnerabilities and package details from the Trivy database.
- `summary.json`: checked-out Git revision, local image ID, archive/report hashes and finding counts.
- `trivy-version.txt`: scanner and database version information.

The workflow pins the scanner release and archive SHA-256. It exports the locally built image once, then scans the same archive twice. The validator checks the archive's image configuration digest against the local image ID, verifies both reports' embedded image IDs, and requires versioned SBOM components and OS packages. Findings are reported even when their severity is high; scanner, database, report validation and artifact-upload errors fail the job.

**Scope:** this does not scan every image used in the rollback drills, certify an image as safe, or gate deployment. The base image tag and vulnerability database can change, so findings are a snapshot. Later exercises can enforce a tested policy on the exact artifact that will be deployed.

Interview takeaway: an SBOM tells you what is inside an image; a vulnerability scan checks the inventory against known vulnerabilities. Using the same immutable image archive keeps those results comparable.

References: [Trivy SBOM](https://trivy.dev/docs/latest/guide/supply-chain/sbom/) · [Trivy image CLI](https://trivy.dev/docs/latest/guide/references/configuration/cli/trivy_image/).
