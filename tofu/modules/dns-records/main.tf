terraform {
  required_version = ">= 1.7.0"

  required_providers {
    gandi = {
      source  = "go-gandi/gandi"
      version = "~> 2.3"
    }
  }
}

resource "gandi_livedns_record" "this" {
  for_each = var.records

  zone   = each.value.zone
  name   = each.value.name
  type   = each.value.type
  ttl    = each.value.ttl
  values = each.value.values
}
