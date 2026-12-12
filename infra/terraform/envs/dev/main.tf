data "terraform_remote_state" "strata" {
  backend = "s3"
  config = {
    bucket = var.strata_state_bucket
    key    = var.strata_state_key
    region = var.region
  }
}

resource "aws_ecr_repository" "trawl" {
  name                 = "trawl-dev"
  image_tag_mutability = "IMMUTABLE"
  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "trawl" {
  repository = aws_ecr_repository.trawl.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "keep the last 15 images"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 15 }
      action       = { type = "expire" }
    }]
  })
}

resource "aws_secretsmanager_secret" "sources" {
  name        = "trawl-dev/sources"
  description = "Per-source settings merged over trawl.yaml (JSON: {source: {setting: value}})."
}

module "fleet" {
  count  = var.image_tag == null ? 0 : 1
  source = "../../modules/worker_fleet"

  name                = "trawl-dev"
  image_uri           = "${aws_ecr_repository.trawl.repository_url}:${var.image_tag}"
  landing_bucket_name = data.terraform_remote_state.strata.outputs.landing_bucket_name
  producer_policy_arn = data.terraform_remote_state.strata.outputs.producer_policy_arn
  source_secrets_arn  = aws_secretsmanager_secret.sources.arn
  schedule_enabled    = var.schedule_enabled
}
