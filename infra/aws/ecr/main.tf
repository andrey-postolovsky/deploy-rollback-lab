resource "aws_ecr_repository" "lab" {
  name                 = var.repository_name
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false

  encryption_configuration {
    encryption_type = "AES256"
  }

  image_scanning_configuration {
    scan_on_push = true
  }

  tags = {
    Project   = "deploy-rollback-lab"
    ManagedBy = "Terraform"
  }
}

module "image_access" {
  source         = "./modules/image-access"
  repository_arn = aws_ecr_repository.lab.arn
}
