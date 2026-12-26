# Note: On Qdrant Cloud Free tier, clusters can be provisioned via the web console
# (https://cloud.qdrant.io) and imported via `terraform import`, or managed directly.
# This file provides the configuration and references.

variable "qdrant_cloud_api_key" {
  description = "Qdrant Cloud Management API key (from cloud.qdrant.io)"
  type        = string
  default     = ""
  sensitive   = true
}

variable "qdrant_account_id" {
  description = "Qdrant Cloud Account ID"
  type        = string
  default     = ""
}

provider "qdrant-cloud" {
  api_key = var.qdrant_cloud_api_key
}
