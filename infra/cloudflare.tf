# Cloudflare D1 Database for Bible API v2
resource "cloudflare_d1_database" "bible_v2" {
  account_id = var.cloudflare_account_id
  name       = "bible_v2"
}

# Cloudflare Access Application for protecting evaluation write routes
# e.g., /v2/eval/admin/*
resource "cloudflare_access_application" "eval_admin" {
  count            = var.cloudflare_zone_id != "" ? 1 : 0
  zone_id          = var.cloudflare_zone_id
  name             = "Bible Search Evaluation Admin"
  domain           = "api.nyiregyhazimetodista.hu/v2/eval/admin"
  type             = "self_hosted"
  session_duration = "24h"
}

resource "cloudflare_access_policy" "owner_only" {
  count          = var.cloudflare_zone_id != "" ? 1 : 0
  application_id = cloudflare_access_application.eval_admin[0].id
  zone_id        = var.cloudflare_zone_id
  name           = "Owner only policy"
  precedence     = 1
  decision       = "allow"

  include {
    email = [var.owner_email]
  }
}
