variable "project" {
  description = "Name prefix for every resource."
  type        = string
  default     = "ragbench"
}

variable "region" {
  description = "AWS region. ap-south-1 is Mumbai. A new account on the free plan may only use its home region (set it in terraform.tfvars)."
  type        = string
  default     = "ap-south-1"
}

variable "allowed_account_ids" {
  description = "AWS account IDs Terraform may change. Set it so a CLI signed in to the wrong account fails instead of creating resources there. null allows any account."
  type        = list(string)
  default     = null
}

variable "github_repo" {
  description = "owner/name of the GitHub repository allowed to deploy (through OIDC, from the main branch)."
  type        = string
  default     = "harsha-vardhan-dangeti/rag-benchmark"
}

variable "github_oidc_subject_prefix" {
  description = "GitHub's immutable OIDC subject prefix for the repository (repo:OWNER@OWNER_ID/REPO@REPO_ID), shown by `gh api repos/OWNER/REPO/actions/oidc/customization/sub` as sub_claim_prefix. Empty to accept only the name form."
  type        = string
  default     = "repo:harsha-vardhan-dangeti@79377462/rag-benchmark@1491140549"
}

variable "alert_email" {
  description = "Where AWS Budgets sends spending alerts."
  type        = string
}

variable "monthly_budget_usd" {
  description = "Monthly spend that triggers an alert email (at 80% actual and 100% forecast)."
  type        = number
  default     = 25
}

variable "instance_type" {
  description = "EC2 size for the API, worker, Postgres and Redis. t4g.small (2 GB, plus 2 GB of swap) is the cheapest that fits; t4g.medium gives the worker more room."
  type        = string
  default     = "t4g.small"
}

variable "data_volume_gb" {
  description = "Size of the separate disk that holds Postgres, Redis and the model cache. It outlives the server."
  type        = number
  default     = 10
}

variable "backup_retention_days" {
  description = "How long nightly database dumps are kept in S3."
  type        = number
  default     = 14
}
