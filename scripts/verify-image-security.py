#!/usr/bin/env python3
"""Check that the reports are nonempty and tied to the exported image."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys
import tarfile


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha256_file(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def archive_image_id(path):
    with tarfile.open(path, "r:*") as archive:
        manifest = json.load(archive.extractfile("manifest.json"))
        require(len(manifest) == 1, "Expected exactly one exported image")
        config = archive.extractfile(manifest[0]["Config"]).read()
        return "sha256:" + hashlib.sha256(config).hexdigest()


def validate(archive, image_id, revision, out):
    require(re.fullmatch(r"sha256:[0-9a-f]{64}", image_id), "Invalid image ID")
    require(re.fullmatch(r"[0-9a-f]{40,64}", revision), "Invalid Git revision")
    require(archive_image_id(archive) == image_id, "Archive config digest differs from built image ID")
    sbom_path = out / "sbom.cdx.json"
    scan_path = out / "vulnerabilities.json"
    sbom = json.loads(sbom_path.read_text())
    scan = json.loads(scan_path.read_text())
    require(sbom.get("bomFormat") == "CycloneDX", "Expected CycloneDX SBOM")
    properties = sbom.get("metadata", {}).get("component", {}).get("properties") or []
    ids = [p.get("value") for p in properties if p.get("name") == "aquasecurity:trivy:ImageID"]
    require(ids == [image_id], "SBOM image ID does not match built image")
    components = sbom.get("components") or []
    require(any(c.get("name") and c.get("version") for c in components),
            "SBOM contains no versioned package components")
    require(not sbom.get("vulnerabilities"), "Inventory unexpectedly contains vulnerability findings")
    require(scan.get("Metadata", {}).get("ImageID") == image_id,
            "Vulnerability report image ID does not match built image")
    results = scan.get("Results") or []
    os_packages = [p for r in results if r.get("Class") == "os-pkgs"
                   for p in (r.get("Packages") or [])]
    require(any(p.get("Name") and p.get("Version") for p in os_packages),
            "Vulnerability report contains no versioned OS packages")
    counts = Counter(v.get("Severity", "UNKNOWN") for r in results
                     for v in (r.get("Vulnerabilities") or []))
    return {
        "git_revision": revision,
        "image_id": image_id,
        "archive_sha256": sha256_file(archive),
        "sbom_sha256": sha256_file(sbom_path),
        "vulnerability_report_sha256": sha256_file(scan_path),
        "sbom_components": len(components),
        "os_packages": len(os_packages),
        "vulnerability_findings": sum(counts.values()),
        "findings_by_severity": dict(sorted(counts.items())),
        "policy": "report-only",
    }


if __name__ == "__main__":
    try:
        archive, image_id, revision, out = sys.argv[1:]
        out = Path(out)
        result = validate(archive, image_id, revision, out)
    except (ValueError, KeyError, TypeError, OSError, tarfile.TarError) as error:
        sys.exit(f"Image security verification failed: {error}")
    (out / "summary.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
