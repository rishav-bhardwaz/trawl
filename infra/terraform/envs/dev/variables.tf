variable "region" {
  type    = string
  default = "ap-south-1"
}

variable "strata_state_bucket" {
  description = "Bucket holding strata's Terraform state; its outputs give the landing bucket and producer policy."
  type        = string
}

variable "strata_state_key" {
  type    = string
  default = "strata/dev.tfstate"
}

variable "image_tag" {
  description = "trawl image tag in this env's ECR repository. Null creates the repository only (first apply, before an image is pushed)."
  type        = string
  default     = null
}

variable "schedule_enabled" {
  type    = bool
  default = false
}
