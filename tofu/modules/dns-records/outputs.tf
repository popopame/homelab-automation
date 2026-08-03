output "records" {
  description = "Managed DNS record resources."
  value       = gandi_livedns_record.this
}
