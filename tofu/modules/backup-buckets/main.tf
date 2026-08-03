terraform {
  required_version = ">= 1.7.0"

  required_providers {
    scaleway = {
      source  = "scaleway/scaleway"
      version = "~> 2.0"
    }
  }
}

resource "scaleway_object_bucket" "backup" {
  name       = var.backup_bucket_name
  region     = var.region
  project_id = var.project_id

  versioning { enabled = true }

  lifecycle_rule {
    id      = var.backup_lifecycle_rule_id
    enabled = true
    noncurrent_version_expiration { noncurrent_days = var.backup_noncurrent_retention_days }
    abort_incomplete_multipart_upload_days = var.abort_incomplete_multipart_upload_days
  }
}

resource "scaleway_object_bucket_acl" "backup" {
  bucket     = scaleway_object_bucket.backup.id
  acl        = "private"
  project_id = var.project_id
}

resource "scaleway_object_bucket" "media" {
  count = var.media_bucket_name == null ? 0 : 1

  name       = var.media_bucket_name
  region     = var.region
  project_id = var.project_id

  lifecycle_rule {
    id      = var.media_lifecycle_rule_id
    enabled = true
    expiration { days = var.media_retention_days }
    abort_incomplete_multipart_upload_days = var.abort_incomplete_multipart_upload_days
  }
}

resource "scaleway_object_bucket_acl" "media" {
  count = var.media_bucket_name == null ? 0 : 1

  bucket     = scaleway_object_bucket.media[0].id
  acl        = "private"
  project_id = var.project_id
}

resource "scaleway_iam_application" "manage" {
  name        = var.manage_application_name
  description = var.manage_application_description
}

resource "scaleway_iam_policy" "manage" {
  name           = var.manage_policy_name
  description    = var.manage_policy_description
  application_id = scaleway_iam_application.manage.id

  rule {
    project_ids          = [var.project_id]
    permission_set_names = ["ObjectStorageFullAccess"]
  }
}

resource "scaleway_iam_api_key" "manage" {
  application_id     = scaleway_iam_application.manage.id
  default_project_id = var.project_id
  expires_at         = var.api_key_expires_at
  description        = var.manage_key_description
}

resource "scaleway_iam_application" "backup" {
  name        = var.backup_application_name
  description = var.backup_application_description
}

resource "scaleway_iam_policy" "backup" {
  name           = var.backup_policy_name
  description    = var.backup_policy_description
  application_id = scaleway_iam_application.backup.id

  rule {
    project_ids = [var.project_id]
    permission_set_names = [
      "ObjectStorageBucketsRead",
      "ObjectStorageObjectsRead",
      "ObjectStorageObjectsWrite",
    ]
  }
}

resource "scaleway_iam_api_key" "backup" {
  application_id     = scaleway_iam_application.backup.id
  default_project_id = var.project_id
  expires_at         = var.api_key_expires_at
  description        = var.backup_key_description
}
