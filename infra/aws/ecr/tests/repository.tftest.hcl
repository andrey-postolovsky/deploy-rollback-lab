mock_provider "aws" {}

run "rollback_safe_defaults" {
  command = plan

  assert {
    condition     = aws_ecr_repository.lab.name == "deploy-rollback-lab"
    error_message = "Unexpected default repository name."
  }

  assert {
    condition     = aws_ecr_repository.lab.image_tag_mutability == "IMMUTABLE"
    error_message = "Release tags must not be overwritten."
  }

  assert {
    condition     = !aws_ecr_repository.lab.force_delete
    error_message = "Terraform must not force-delete a repository containing images."
  }

  assert {
    condition     = one(aws_ecr_repository.lab.encryption_configuration).encryption_type == "AES256"
    error_message = "The example must request encryption at rest."
  }

  assert {
    condition     = one(aws_ecr_repository.lab.image_scanning_configuration).scan_on_push
    error_message = "The repository must request scan on push."
  }
}

run "custom_repository" {
  command = plan

  variables {
    repository_name = "rollback-stage"
    aws_region      = "us-east-1"
  }

  assert {
    condition     = aws_ecr_repository.lab.name == "rollback-stage"
    error_message = "The name input must reach the repository."
  }
}

run "reject_uppercase_name" {
  command = plan

  variables {
    repository_name = "Rollback"
  }

  expect_failures = [var.repository_name]
}

run "policies_reference_planned_repository" {
  command = plan

  variables {
    repository_name = "rollback-stage"
    aws_region      = "us-east-1"
  }

  override_resource {
    target          = aws_ecr_repository.lab
    override_during = plan
    values = {
      arn = "arn:aws:ecr:us-east-1:111122223333:repository/rollback-stage"
    }
  }

  assert {
    condition = (
      jsondecode(output.publisher_policy_json).Statement[1].Resource == aws_ecr_repository.lab.arn &&
      jsondecode(output.puller_policy_json).Statement[1].Resource == aws_ecr_repository.lab.arn
    )
    error_message = "Both policy documents must use the ARN of this repository."
  }
}
