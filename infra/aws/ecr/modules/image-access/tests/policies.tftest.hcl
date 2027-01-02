variables {
  repository_arn = "arn:aws:ecr:eu-central-1:111122223333:repository/rollback-stage"
}

run "publisher_exact_permissions" {
  command = plan

  assert {
    condition = (
      jsondecode(output.publisher_policy_json).Version == "2012-10-17" &&
      length(jsondecode(output.publisher_policy_json).Statement) == 2 &&
      jsondecode(output.publisher_policy_json).Statement[0].Effect == "Allow" &&
      jsondecode(output.publisher_policy_json).Statement[0].Resource == "*" &&
      toset(jsondecode(output.publisher_policy_json).Statement[0].Action) == toset(["ecr:GetAuthorizationToken"]) &&
      jsondecode(output.publisher_policy_json).Statement[1].Effect == "Allow" &&
      jsondecode(output.publisher_policy_json).Statement[1].Resource == var.repository_arn &&
      toset(jsondecode(output.publisher_policy_json).Statement[1].Action) == toset([
        "ecr:BatchCheckLayerAvailability",
        "ecr:BatchGetImage",
        "ecr:CompleteLayerUpload",
        "ecr:InitiateLayerUpload",
        "ecr:PutImage",
        "ecr:UploadLayerPart",
      ])
    )
    error_message = "The publishing policy must only allow token authentication and upload to the chosen repository."
  }
}

run "puller_exact_permissions" {
  command = plan

  assert {
    condition = (
      jsondecode(output.puller_policy_json).Version == "2012-10-17" &&
      length(jsondecode(output.puller_policy_json).Statement) == 2 &&
      jsondecode(output.puller_policy_json).Statement[0].Effect == "Allow" &&
      jsondecode(output.puller_policy_json).Statement[0].Resource == "*" &&
      toset(jsondecode(output.puller_policy_json).Statement[0].Action) == toset(["ecr:GetAuthorizationToken"]) &&
      jsondecode(output.puller_policy_json).Statement[1].Effect == "Allow" &&
      jsondecode(output.puller_policy_json).Statement[1].Resource == var.repository_arn &&
      toset(jsondecode(output.puller_policy_json).Statement[1].Action) == toset([
        "ecr:BatchCheckLayerAvailability",
        "ecr:BatchGetImage",
        "ecr:GetDownloadUrlForLayer",
      ])
    )
    error_message = "The pulling policy must not grant publish, delete or administrator actions."
  }
}

run "reject_wildcard_repository" {
  command = plan

  variables {
    repository_arn = "arn:aws:ecr:eu-central-1:111122223333:repository/*"
  }

  expect_failures = [var.repository_arn]
}
