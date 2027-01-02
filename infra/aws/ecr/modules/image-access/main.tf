terraform {
  required_version = ">= 1.17.3"
}

variable "repository_arn" {
  description = "Exact ECR repository ARN, not a wildcard."
  type        = string

  validation {
    condition     = can(regex("^arn:[a-z0-9-]+:ecr:[a-z0-9-]+:[0-9]{12}:repository/[a-z0-9._/-]+$", var.repository_arn))
    error_message = "Provide a specific ECR repository ARN without wildcards."
  }
}

locals {
  authenticate = {
    Sid      = "RegistryAuthentication"
    Effect   = "Allow"
    Action   = ["ecr:GetAuthorizationToken"]
    Resource = "*"
  }

  publisher = {
    Sid    = "PublishImages"
    Effect = "Allow"
    Action = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:BatchGetImage",
      "ecr:CompleteLayerUpload",
      "ecr:InitiateLayerUpload",
      "ecr:PutImage",
      "ecr:UploadLayerPart",
    ]
    Resource = var.repository_arn
  }

  puller = {
    Sid    = "PullImages"
    Effect = "Allow"
    Action = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:BatchGetImage",
      "ecr:GetDownloadUrlForLayer",
    ]
    Resource = var.repository_arn
  }
}

output "publisher_policy_json" {
  description = "Identity policy document for a CI image publisher."
  value = jsonencode({
    Version   = "2012-10-17"
    Statement = [local.authenticate, local.publisher]
  })
}

output "puller_policy_json" {
  description = "Identity policy document for an image-pulling principal."
  value = jsonencode({
    Version   = "2012-10-17"
    Statement = [local.authenticate, local.puller]
  })
}
