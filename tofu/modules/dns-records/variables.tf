variable "records" {
  description = "DNS record sets keyed by a stable caller-chosen identifier. Values for TXT records must follow the provider's quoting rules."
  type = map(object({
    zone   = string
    name   = string
    type   = string
    ttl    = optional(number, 300)
    values = list(string)
  }))
  default = {}
}
