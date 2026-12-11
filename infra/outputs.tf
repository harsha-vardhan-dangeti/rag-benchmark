output "site_url" {
  description = "The app, the landing page and (under /api) the API."
  value       = "https://${aws_cloudfront_distribution.main.domain_name}"
}

output "api_url" {
  description = "Give this to the GitHub check (api-url)."
  value       = "https://${aws_cloudfront_distribution.main.domain_name}/api"
}

output "instance_id" {
  description = "Open a shell with: aws ssm start-session --target <instance_id>"
  value       = aws_instance.app.id
}

output "backup_bucket" {
  description = "Nightly pg_dump files (postgres/YYYY-MM-DD.dump), kept backup_retention_days."
  value       = aws_s3_bucket.backups.id
}

output "github_variables" {
  description = "Repository variables for .github/workflows/deploy.yml (Settings > Secrets and variables > Actions > Variables)."
  value = {
    AWS_REGION        = var.region
    AWS_ROLE_ARN      = aws_iam_role.github_deploy.arn
    ECR_REPOSITORY    = aws_ecr_repository.backend.repository_url
    INSTANCE_ID       = aws_instance.app.id
    SITE_BUCKET       = aws_s3_bucket.site.id
    DISTRIBUTION_ID   = aws_cloudfront_distribution.main.id
    COGNITO_CLIENT_ID = aws_cognito_user_pool_client.web.id
  }
}
