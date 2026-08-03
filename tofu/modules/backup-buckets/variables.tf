variable "project_id" {
  type = string
}

variable "region" {
  type    = string
  default = "fr-par"
}

variable "backup_bucket_name" {
  type = string
}

variable "media_bucket_name" {
  type     = string
  default  = null
  nullable = true
}

variable "backup_noncurrent_retention_days" {
  type    = number
  default = 90
}

variable "backup_lifecycle_rule_id" {
  type    = string
  default = "expire-noncurrent-versions"
}

variable "media_retention_days" {
  type    = number
  default = 30
}

variable "media_lifecycle_rule_id" {
  type    = string
  default = "expire-old-media"
}

variable "abort_incomplete_multipart_upload_days" {
  type    = number
  default = 7
}

variable "manage_application_name" {
  type    = string
  default = "storage-management"
}

variable "backup_application_name" {
  type    = string
  default = "backup-writer"
}

variable "manage_application_description" {
  type    = string
  default = "Object Storage management identity."
}

variable "manage_policy_name" {
  type    = string
  default = "storage-management-fullaccess"
}

variable "manage_policy_description" {
  type    = string
  default = "Full Object Storage access, project-scoped."
}

variable "manage_key_description" {
  type    = string
  default = "Object Storage management key; do not install on backup clients."
}

variable "backup_application_description" {
  type    = string
  default = "Backup writer with no delete permission."
}

variable "backup_policy_name" {
  type    = string
  default = "backup-writer-rw-nodelete"
}

variable "backup_policy_description" {
  type    = string
  default = "Read/write without delete, project-scoped."
}

variable "backup_key_description" {
  type    = string
  default = "Backup writer key without delete permission."
}

variable "api_key_expires_at" {
  type        = string
  description = "Required RFC3339 expiry for generated API keys."
  validation {
    condition     = can(formatdate("YYYY-MM-DD", var.api_key_expires_at))
    error_message = "api_key_expires_at must be an RFC3339 timestamp."
  }
}
