# AWS ECR foundation (plan-only lab)

This is the first cloud infrastructure step for the rollback lab. ECR stores release images; Kubernetes can deploy an exact previous image instead of rebuilding it.

```mermaid
flowchart LR
    Build["CI builds and scans an image"] -.->|"Future AWS push"| ECR["ECR: immutable release tags"]
    ECR -.->|"Future pull by digest"| EKS["EKS workload"]
    ECR -.->|"Previous retained image"| Rollback["Rollback"]
    Test["Terraform mock plan in CI"] -->|"Checks desired settings"| ECR
```

Only the Terraform configuration and mocked tests are implemented here. The dotted paths describe the intended future flow, not a deployed system.

| Setting | Why |
| --- | --- |
| Immutable tags | Prevent overwriting an existing release tag; deploy by digest for precise identity. |
| AES-256 | Requests server-side encryption at rest. |
| Scan on push | Requests ECR image scanning; account-level scanning configuration also matters. Findings alone do not block a deployment. |
| Force delete disabled | A Terraform destroy cannot forcibly delete a non-empty repository. This is not a guarantee against other deletion paths. |

No lifecycle expiration is configured in this first example. Retain the images needed for rollback before adding an expiration policy; storage can incur charges in a real AWS account.

## Validate without AWS credentials

Use Terraform 1.17.3 and the committed AWS provider lockfile.

```bash
cd infra/aws/ecr
terraform fmt -check -recursive
terraform init -backend=false -lockfile=readonly
terraform validate
terraform test
```

The test file uses `mock_provider "aws"` and every run explicitly uses `command = plan`. Tests check the planned defaults, a custom name and an invalid name. Provider installation requires access to the Terraform Registry, but mocked plans do not contact AWS or create real resources. The GitHub Actions workflow runs the same commands with no AWS credentials configured.

Do not run a real `terraform apply` for this exercise. Before provisioning anything, agree on the account, region, access policy, state backend, cost and cleanup. The lab has no EKS cluster, IAM roles, remote state or image-push automation yet.

## Interview takeaway

Tag immutability makes accidental replacement of a release tag harder, while using an image digest identifies the exact image. Neither helps if the rollback image has already been deleted. In CI, a mocked Terraform plan tests the configuration against the provider schema; it does not prove that AWS permissions, quotas or actual service behavior will work.

References: [ECR repository resource](https://registry.terraform.io/providers/hashicorp/aws/6.75.0/docs/resources/ecr_repository) · [Terraform mock providers](https://developer.hashicorp.com/terraform/language/tests/mocking).
