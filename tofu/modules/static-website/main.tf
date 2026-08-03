terraform {
  required_version = ">= 1.7.0"

  required_providers {
    scaleway = {
      source  = "scaleway/scaleway"
      version = "~> 2.0"
    }
  }
}

resource "scaleway_object_bucket" "this" {
  name       = var.bucket_name
  region     = var.region
  project_id = var.project_id

  versioning { enabled = true }

  lifecycle_rule {
    id      = "expire-old-deploy-versions"
    enabled = true
    noncurrent_version_expiration { noncurrent_days = var.noncurrent_retention_days }
    abort_incomplete_multipart_upload_days = var.abort_incomplete_multipart_upload_days
  }
}

resource "scaleway_object_bucket_acl" "this" {
  bucket     = scaleway_object_bucket.this.id
  acl        = "private"
  project_id = var.project_id
}

resource "scaleway_object_bucket_policy" "this" {
  bucket     = scaleway_object_bucket.this.id
  project_id = var.project_id
  policy = jsonencode({
    Version = "2023-04-17"
    Id      = "PublicWebsiteRead"
    Statement = concat(
      [for application in var.administrator_applications : {
        Sid       = application.sid
        Effect    = "Allow"
        Principal = { SCW = "application_id:${application.application_id}" }
        Action    = ["s3:*"]
        Resource  = [scaleway_object_bucket.this.name, "${scaleway_object_bucket.this.name}/*"]
      }],
      [{
        Sid       = "PublicWebsiteRead"
        Effect    = "Allow"
        Principal = "*"
        Action    = ["s3:GetObject"]
        Resource  = ["${scaleway_object_bucket.this.name}/*"]
      }]
    )
  })
}

resource "scaleway_object_bucket_website_configuration" "this" {
  bucket     = scaleway_object_bucket.this.id
  project_id = var.project_id
  index_document { suffix = var.index_document }
  error_document { key = var.error_document }
}

resource "scaleway_edge_services_plan" "this" {
  name       = var.edge_plan
  project_id = var.project_id
}

resource "scaleway_edge_services_pipeline" "this" {
  name        = var.pipeline_name
  description = var.pipeline_description
  project_id  = var.project_id
  depends_on  = [scaleway_edge_services_plan.this]
}

resource "scaleway_edge_services_backend_stage" "this" {
  pipeline_id = scaleway_edge_services_pipeline.this.id
  project_id  = var.project_id
  s3_backend_config {
    bucket_name   = scaleway_object_bucket.this.name
    bucket_region = var.region
    is_website    = true
  }
  depends_on = [scaleway_object_bucket_policy.this, scaleway_object_bucket_website_configuration.this]
}

resource "scaleway_edge_services_cache_stage" "this" {
  pipeline_id      = scaleway_edge_services_pipeline.this.id
  backend_stage_id = scaleway_edge_services_backend_stage.this.id
  fallback_ttl     = var.cache_fallback_ttl
  project_id       = var.project_id
}

resource "scaleway_edge_services_tls_stage" "this" {
  pipeline_id         = scaleway_edge_services_pipeline.this.id
  cache_stage_id      = scaleway_edge_services_cache_stage.this.id
  managed_certificate = true
  project_id          = var.project_id
}

resource "scaleway_edge_services_dns_stage" "this" {
  pipeline_id  = scaleway_edge_services_pipeline.this.id
  tls_stage_id = scaleway_edge_services_tls_stage.this.id
  fqdns        = [var.hostname]
  project_id   = var.project_id
}

resource "scaleway_edge_services_head_stage" "this" {
  pipeline_id   = scaleway_edge_services_pipeline.this.id
  head_stage_id = scaleway_edge_services_dns_stage.this.id
}
