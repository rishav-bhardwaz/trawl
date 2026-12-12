variable "name" {
  description = "Prefix for every resource, e.g. trawl-dev."
  type        = string
}

variable "image_uri" {
  description = "trawl container image (ECR) - one image serves both handlers."
  type        = string
}

variable "landing_bucket_name" {
  description = "strata landing bucket (from strata's Terraform outputs)."
  type        = string
}

variable "producer_policy_arn" {
  description = "strata's producer IAM policy: write landing/*, read indexes/*."
  type        = string
}

variable "families" {
  description = "Per source family: concurrency, batching and timeouts. Boards block, so they get the least concurrency."
  type = map(object({
    max_concurrency   = number
    batch_size        = number
    timeout_seconds   = number
    memory_mb         = number
    max_receive_count = number
    browser           = bool
  }))
  default = {
    board = { max_concurrency = 2, batch_size = 1, timeout_seconds = 900, memory_mb = 2048, max_receive_count = 2, browser = true }
    ats   = { max_concurrency = 10, batch_size = 5, timeout_seconds = 600, memory_mb = 1024, max_receive_count = 3, browser = false }
    web   = { max_concurrency = 4, batch_size = 2, timeout_seconds = 900, memory_mb = 1536, max_receive_count = 3, browser = false }
  }
}

variable "schedule_expression" {
  description = "When the planner runs."
  type        = string
  default     = "cron(30 0 * * ? *)" # 06:00 IST daily
}

variable "schedule_enabled" {
  description = "Ships disabled: enable after a hand-invoked run has been checked in the warehouse."
  type        = bool
  default     = false
}

variable "source_secrets_arn" {
  description = "Optional Secrets Manager secret with per-source settings."
  type        = string
  default     = null
}

variable "log_retention_days" {
  type    = number
  default = 30
}

variable "alarm_topic_arn" {
  description = "SNS topic for DLQ and error alarms; null disables notifications."
  type        = string
  default     = null
}

variable "tags" {
  type    = map(string)
  default = {}
}
