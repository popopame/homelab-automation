variable "project_id" {
  type = string
}

variable "region" {
  type    = string
  default = "fr-par"
}

variable "bucket_name" {
  type = string
}

variable "hostname" {
  type = string
}

variable "pipeline_name" {
  type = string
}

variable "pipeline_description" {
  type    = string
  default = "Static website delivery pipeline."
}

variable "administrator_applications" {
  description = "Ordered IAM policy statements granting applications administrative access."
  type = list(object({
    sid            = string
    application_id = string
  }))
  default = []
}

variable "edge_plan" {
  type    = string
  default = "starter"
}

variable "noncurrent_retention_days" {
  type    = number
  default = 30
}

variable "abort_incomplete_multipart_upload_days" {
  type    = number
  default = 7
}

variable "cache_fallback_ttl" {
  type    = number
  default = 300
}

variable "index_document" {
  type    = string
  default = "index.html"
}

variable "error_document" {
  type    = string
  default = "404.html"
}
