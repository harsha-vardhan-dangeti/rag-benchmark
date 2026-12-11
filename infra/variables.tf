variable "project" {
  description = "Name prefix for every resource."
  type        = string
  default     = "ragbench"
}

variable "region" {
  description = "AWS region. ap-south-1 is Mumbai."
  type        = string
  default     = "ap-south-1"
}

variable "github_repo" {
  description = "owner/name of the GitHub repository allowed to deploy (through OIDC, from the main branch)."
  type        = string
  default     = "harsha-vardhan-dangeti/rag-benchmark"
}

variable "alert_email" {
  description = "Where AWS Budgets sends spending alerts."
  type        = string
}

variable "monthly_budget_usd" {
  description = "Monthly spend that triggers an alert email (at 80% actual and 100% forecast)."
  type        = number
  default     = 40
}

variable "instance_type" {
  description = "EC2 size for the API, worker and Redis. Graviton (t4g) is cheaper; the worker needs about 3 GB."
  type        = string
  default     = "t4g.medium"
}

variable "db_instance_class" {
  description = "RDS size. db.t4g.micro is the smallest that runs Postgres 17."
  type        = string
  default     = "db.t4g.micro"
}

variable "db_deletion_protection" {
  description = "Stops `terraform destroy` from deleting the database. Set false only when you mean to tear down."
  type        = bool
  default     = true
}
