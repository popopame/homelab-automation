output "backup_repository" {
  value = "s3:https://s3.${var.region}.scw.cloud/${scaleway_object_bucket.backup.name}"
}

output "media_bucket_endpoint" {
  value = var.media_bucket_name == null ? null : "https://s3.${var.region}.scw.cloud/${scaleway_object_bucket.media[0].name}"
}

output "manage_application_id" {
  value = scaleway_iam_application.manage.id
}

output "manage_access_key" {
  value = scaleway_iam_api_key.manage.access_key
}

output "manage_secret_key" {
  value     = scaleway_iam_api_key.manage.secret_key
  sensitive = true
}

output "backup_access_key" {
  value = scaleway_iam_api_key.backup.access_key
}

output "backup_secret_key" {
  value     = scaleway_iam_api_key.backup.secret_key
  sensitive = true
}
