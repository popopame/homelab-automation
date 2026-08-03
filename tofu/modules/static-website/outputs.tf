output "bucket_name" { value = scaleway_object_bucket.this.name }
output "edge_endpoint" { value = "${scaleway_edge_services_pipeline.this.id}.svc.edge.scw.cloud" }
output "url" { value = "https://${var.hostname}" }
