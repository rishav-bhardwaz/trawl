output "queue_urls" {
  value = { for family, q in aws_sqs_queue.work : family => q.url }
}

output "dead_letter_queue_urls" {
  value = { for family, q in aws_sqs_queue.dead : family => q.url }
}

output "planner_function_name" {
  value = aws_lambda_function.planner.function_name
}

output "worker_function_names" {
  value = { for family, f in aws_lambda_function.worker : family => f.function_name }
}
