# AWS ECR foundation (plan-only lab)

This is the first cloud infrastructure step for the rollback lab. ECR stores release images; Kubernetes can deploy an exact previous image instead of rebuilding it.

```mermaid
flowchart LR
    Build["CI builds and scans an image"] -.->|"Future AWS push"| ECR["ECR: immutable release tags"]
    ECR -.->|"Future pull by digest"| EKS["EKS workload"]
    ECR -.->|"Previous retained image"| Rollback["Rollback"]
    Test["Terraform mock plan in CI"] -->|"Checks desired settings"| ECR
```

Only the Terraform configuration, example policy documents and plan tests are implemented here. The dotted paths describe the intended future flow, not a deployed system.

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
terraform -chdir=modules/image-access init -backend=false
terraform -chdir=modules/image-access test
terraform test
```

The test file uses `mock_provider "aws"` and every run explicitly uses `command = plan`. Tests check the planned defaults, a custom name, an invalid name and the policy outputs referencing the planned repository ARN. The provider-free child module separately tests exact policy actions and rejects wildcard repository ARNs. Provider installation requires access to the Terraform Registry, but mocked plans do not contact AWS or create real resources. The GitHub Actions workflow runs the same commands with no AWS credentials configured.

Do not run a real `terraform apply` for this exercise. Before provisioning anything, agree on the account, region, access policy, state backend, cost and cleanup. The lab has no EKS cluster, IAM roles, remote state or image-push automation yet.

## Separate publisher and puller permissions

The module exports two identity policy JSON documents, without creating or attaching an IAM policy or role. Their repository-specific permissions use the ECR repository ARN returned by the resource, rather than a hard-coded account or region.

```mermaid
flowchart LR
    CI["Future CI publisher"] -->|"Token + upload permissions"| ECR["One ECR repository"]
    Node["Future image puller"] -->|"Token + download permissions"| ECR
    Test["Provider-free Terraform tests"] -->|"Check JSON actions and scope"| Policy["Two policy documents"]
```

| Example principal | Repository permissions |
| --- | --- |
| CI publisher | Upload layers and publish an image manifest; check layers and read the manifest. |
| Image puller | Check layers, read the manifest, and download layers; cannot publish or delete images through this policy. |

Both documents allow `ecr:GetAuthorizationToken` with `Resource = "*"` because that operation is not scoped to a repository ARN. The actual image operations are restricted to one repository; no delete or administrative permissions are included. These are permission examples, not guarantees against additional permissions from other policies.

For EKS on EC2, the node's IAM role is responsible for image pulls; on Fargate, the pod execution role is responsible. This example does not provision either role, authenticate CI, or replace a complete cluster role policy for other required images. Live AWS authorization, trust policies and image pushes/pulls are outside these tests.

References: [ECR publishing permissions](https://docs.aws.amazon.com/AmazonECR/latest/userguide/image-push-iam.html) · [ECR with EKS](https://docs.aws.amazon.com/AmazonECR/latest/userguide/ECR_on_EKS.html) · [ECR action and resource scope](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ecr.html).

## Interview takeaway

Tag immutability makes accidental replacement of a release tag harder, while using an image digest identifies the exact image. Neither helps if the rollback image has already been deleted. In CI, a mocked Terraform plan tests the configuration against the provider schema; it does not prove that AWS permissions, quotas or actual service behavior will work.

References: [ECR repository resource](https://registry.terraform.io/providers/hashicorp/aws/6.75.0/docs/resources/ecr_repository) · [Terraform mock providers](https://developer.hashicorp.com/terraform/language/tests/mocking).
