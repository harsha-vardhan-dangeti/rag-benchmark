# The backend's settings, in SSM Parameter Store under /<project>/. deploy.sh writes them to the server's
# .env on every deploy. Secrets are SecureString (encrypted with the AWS-managed SSM key); standard
# parameters are free.

resource "random_password" "app_secret" {
  length  = 48
  special = false
}

resource "random_password" "db_admin" {
  length  = 32
  special = false # the passwords go into connection URLs
}

resource "random_password" "db_app" {
  length  = 32
  special = false
}

locals {
  # Postgres runs in the "db" container on the server; only containers on its Docker network can reach it.
  db_host = "db"
  settings = {
    AUTH_MODE            = "cognito"
    AWS_REGION           = var.region
    COGNITO_USER_POOL_ID = aws_cognito_user_pool.main.id
    COGNITO_CLIENT_ID    = aws_cognito_user_pool_client.web.id
    STORAGE_BACKEND      = "s3"
    S3_BUCKET            = aws_s3_bucket.documents.id
    CORS_ORIGINS         = "https://${aws_cloudfront_distribution.main.domain_name}"
  }
  secrets = {
    DATABASE_URL       = "postgresql+psycopg://rag_app:${random_password.db_app.result}@${local.db_host}:5432/ragbench"
    ADMIN_DATABASE_URL = "postgresql+psycopg://ragbench_admin:${random_password.db_admin.result}@${local.db_host}:5432/ragbench"
    POSTGRES_PASSWORD  = random_password.db_admin.result # read by the db container on first start
    APP_SECRET         = random_password.app_secret.result
  }
}

resource "aws_ssm_parameter" "settings" {
  for_each = local.settings
  name     = "/${var.project}/${each.key}"
  type     = "String"
  value    = each.value
}

resource "aws_ssm_parameter" "secrets" {
  for_each = local.secrets
  name     = "/${var.project}/${each.key}"
  type     = "SecureString"
  value    = each.value
}
