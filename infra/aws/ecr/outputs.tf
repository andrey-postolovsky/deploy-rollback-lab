output "repository_url" {
  description = "Registry URL to use when tagging and pulling images."
  value       = aws_ecr_repository.lab.repository_url
}

output "repository_arn" {
  description = "Repository ARN for a scoped IAM policy."
  value       = aws_ecr_repository.lab.arn
}
