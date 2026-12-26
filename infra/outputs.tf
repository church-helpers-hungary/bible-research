output "d1_database_id" {
  description = "The ID of the bible_v2 D1 database to put in wrangler.toml"
  value       = cloudflare_d1_database.bible_v2.id
}

output "d1_database_name" {
  description = "The name of the D1 database"
  value       = cloudflare_d1_database.bible_v2.name
}
