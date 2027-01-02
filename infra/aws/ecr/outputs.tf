output "repository_url" {
  description = "Registry URL to use when tagging and pulling images."
  value       = aws_ecr_repository.lab.repository_url
}

output "repository_arn" {
  description = "Repository ARN for a scoped IAM policy."
  value       = aws_ecr_repository.lab.arn
}

output "publisher_policy_json" {
  description = "Example CI publisher identity policy; not attached to any IAM principal."
  value       = module.image_access.publisher_policy_json
}

output "puller_policy_json" {
  description = "Example image puller identity policy; not attached to any IAM principal."
  value       = module.image_access.puller_policy_json
}
