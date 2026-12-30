variable "aws_region" {
  description = "AWS region for the example registry."
  type        = string
  default     = "eu-central-1"
}

variable "repository_name" {
  description = "Simple lowercase repository name for the lab."
  type        = string
  default     = "deploy-rollback-lab"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,63}$", var.repository_name))
    error_message = "Use 2–64 lowercase letters, digits or hyphens, beginning with a letter."
  }
}
