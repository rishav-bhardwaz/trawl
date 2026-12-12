output "ecr_repository_url" {
  value = aws_ecr_repository.trawl.repository_url
}

output "queue_urls" {
  value = try(module.fleet[0].queue_urls, {})
}

output "planner_function_name" {
  value = try(module.fleet[0].planner_function_name, null)
}
