locals {
  env_common = merge(
    {
      TRAWL_LANDING_URI = "s3://${var.landing_bucket_name}"
      TRAWL_LOG_LEVEL   = "INFO"
    },
    var.source_secrets_arn == null ? {} : { TRAWL_SOURCE_SECRETS_ARN = var.source_secrets_arn },
  )
  queue_env = { for family, _ in var.families : "TRAWL_QUEUE_${upper(family)}" => aws_sqs_queue.work[family].url }
}

# ---------------------------------------------------------------- queues ----

resource "aws_sqs_queue" "dead" {
  for_each                  = var.families
  name                      = "${var.name}-${each.key}-dlq"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
  tags                      = var.tags
}

resource "aws_sqs_queue" "work" {
  for_each = var.families
  name     = "${var.name}-${each.key}"
  # Must exceed the worker timeout, or a slow unit is delivered twice while still running.
  visibility_timeout_seconds = each.value.timeout_seconds + 60
  message_retention_seconds  = 86400
  sqs_managed_sse_enabled    = true
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dead[each.key].arn
    maxReceiveCount     = each.value.max_receive_count
  })
  tags = var.tags
}

# ------------------------------------------------------------------- IAM ----

data "aws_iam_policy_document" "assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "trawl" {
  name               = "${var.name}-lambda"
  assume_role_policy = data.aws_iam_policy_document.assume.json
  tags               = var.tags
}

resource "aws_iam_role_policy_attachment" "logs" {
  role       = aws_iam_role.trawl.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole"
}

resource "aws_iam_role_policy_attachment" "landing" {
  role       = aws_iam_role.trawl.name
  policy_arn = var.producer_policy_arn
}

data "aws_iam_policy_document" "queues" {
  statement {
    sid       = "Send"
    actions   = ["sqs:SendMessage"]
    resources = [for q in aws_sqs_queue.work : q.arn]
  }
  statement {
    sid       = "Consume"
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ChangeMessageVisibility"]
    resources = [for q in aws_sqs_queue.work : q.arn]
  }
  dynamic "statement" {
    for_each = var.source_secrets_arn == null ? [] : [var.source_secrets_arn]
    content {
      sid       = "SourceSecrets"
      actions   = ["secretsmanager:GetSecretValue"]
      resources = [statement.value]
    }
  }
}

resource "aws_iam_role_policy" "queues" {
  name   = "queues"
  role   = aws_iam_role.trawl.id
  policy = data.aws_iam_policy_document.queues.json
}

# --------------------------------------------------------------- workers ----

resource "aws_cloudwatch_log_group" "worker" {
  for_each          = var.families
  name              = "/aws/lambda/${var.name}-work-${each.key}"
  retention_in_days = var.log_retention_days
  tags              = var.tags
}

resource "aws_lambda_function" "worker" {
  for_each      = var.families
  function_name = "${var.name}-work-${each.key}"
  role          = aws_iam_role.trawl.arn
  package_type  = "Image"
  image_uri     = var.image_uri
  architectures = ["arm64"]
  timeout       = each.value.timeout_seconds
  memory_size   = each.value.memory_mb

  image_config {
    command = ["trawl.runtime.aws.work_handler"]
  }

  environment {
    variables = merge(local.env_common, { TRAWL_BROWSER = each.value.browser ? "1" : "0" })
  }

  depends_on = [aws_cloudwatch_log_group.worker]
  tags       = var.tags
}

resource "aws_lambda_event_source_mapping" "worker" {
  for_each                           = var.families
  event_source_arn                   = aws_sqs_queue.work[each.key].arn
  function_name                      = aws_lambda_function.worker[each.key].arn
  batch_size                         = each.value.batch_size
  maximum_batching_window_in_seconds = each.value.batch_size > 1 ? 5 : 0
  function_response_types            = ["ReportBatchItemFailures"]

  scaling_config {
    maximum_concurrency = max(2, each.value.max_concurrency)
  }
}

# --------------------------------------------------------------- planner ----

resource "aws_cloudwatch_log_group" "planner" {
  name              = "/aws/lambda/${var.name}-plan"
  retention_in_days = var.log_retention_days
  tags              = var.tags
}

resource "aws_lambda_function" "planner" {
  function_name = "${var.name}-plan"
  role          = aws_iam_role.trawl.arn
  package_type  = "Image"
  image_uri     = var.image_uri
  architectures = ["arm64"]
  timeout       = 120
  memory_size   = 512

  image_config {
    command = ["trawl.runtime.aws.plan_handler"]
  }

  environment {
    variables = merge(local.env_common, local.queue_env)
  }

  depends_on = [aws_cloudwatch_log_group.planner]
  tags       = var.tags
}

data "aws_iam_policy_document" "scheduler_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "${var.name}-scheduler"
  assume_role_policy = data.aws_iam_policy_document.scheduler_assume.json
  tags               = var.tags
}

resource "aws_iam_role_policy" "scheduler" {
  name = "invoke-planner"
  role = aws_iam_role.scheduler.id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Effect = "Allow", Action = "lambda:InvokeFunction", Resource = aws_lambda_function.planner.arn }]
  })
}

resource "aws_scheduler_schedule" "plan" {
  name                         = "${var.name}-plan"
  schedule_expression          = var.schedule_expression
  schedule_expression_timezone = "UTC"
  state                        = var.schedule_enabled ? "ENABLED" : "DISABLED"

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_lambda_function.planner.arn
    role_arn = aws_iam_role.scheduler.arn
    input    = jsonencode({})
  }
}

# ---------------------------------------------------------------- alarms ----

resource "aws_cloudwatch_metric_alarm" "dead_letters" {
  for_each            = var.families
  alarm_name          = "${var.name}-${each.key}-dead-letters"
  alarm_description   = "Units whose outcome never reached the landing zone. Inspect the DLQ, then redrive."
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.dead[each.key].name }
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = var.alarm_topic_arn == null ? [] : [var.alarm_topic_arn]
  tags                = var.tags
}

resource "aws_cloudwatch_metric_alarm" "planner_errors" {
  alarm_name          = "${var.name}-planner-errors"
  namespace           = "AWS/Lambda"
  metric_name         = "Errors"
  dimensions          = { FunctionName = aws_lambda_function.planner.function_name }
  statistic           = "Sum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = var.alarm_topic_arn == null ? [] : [var.alarm_topic_arn]
  tags                = var.tags
}
