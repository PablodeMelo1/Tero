terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "2.7.1"
    }
  }
}

locals {
  name = "tero-${var.environment}"
  alarms = {
    cpu    = { metric = "CPUUtilization", threshold = var.thresholds.cpu }
    memory = { metric = "MemoryUtilization", threshold = var.thresholds.memory }
  }
  alarm_names = { for key, alarm in local.alarms : key => "${local.name}-${key}-high" }
  alarm_arns  = { for key, name in local.alarm_names : key => "arn:aws:cloudwatch:${var.region}:${var.account_id}:alarm:${name}" }
}

data "archive_file" "handler" {
  type             = "zip"
  source_file      = "${path.module}/lambda/handler.py"
  output_path      = "${path.root}/.terraform/${local.name}-alarm-handler.zip"
  output_file_mode = "0644"
}

resource "aws_cloudwatch_log_group" "handler" {
  #checkov:skip=CKV_AWS_158:Cifrado administrado por AWS; no crear una CMK de pago en Academy.
  #checkov:skip=CKV_AWS_338:Catorce dias para investigar alertas en Academy; la retencion anual requiere otra politica de auditoria y presupuesto.
  name              = "/aws/lambda/${local.name}-alarm-handler"
  retention_in_days = 14
}

resource "aws_sns_topic" "operations" {
  name              = "${local.name}-operations"
  kms_master_key_id = "alias/aws/sns"
}

resource "aws_sqs_queue" "failed_events" {
  name                      = "${local.name}-alarm-failures"
  message_retention_seconds = 86400
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue_policy" "failed_events" {
  queue_url = aws_sqs_queue.failed_events.url
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "RequireTLS", Effect = "Deny", Principal = "*"
      Action    = "sqs:*", Resource = aws_sqs_queue.failed_events.arn
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}

resource "aws_lambda_function" "handler" {
  #checkov:skip=CKV_AWS_50:No se habilita X-Ray de pago para este procesador de dos alarmas; se conservan logs y metricas nativas.
  #checkov:skip=CKV_AWS_117:Solo utiliza APIs publicas AWS; una VPC agregaria salida NAT o endpoints sin aportar acceso a datos privados.
  #checkov:skip=CKV_AWS_173:Las variables solo contienen nombres y ARN operativos; cifrado administrado por Lambda, sin secretos ni CMK propia.
  #checkov:skip=CKV_AWS_272:Paquete local versionado y vinculado por SHA256; code signing con Signer no forma parte del laboratorio.
  function_name                  = "${local.name}-alarm-handler"
  description                    = "Valida cambios de alarmas de Tero y publica avisos saneados con respuesta operativa."
  role                           = var.lambda_role_arn
  runtime                        = "python3.12"
  handler                        = "handler.lambda_handler"
  filename                       = data.archive_file.handler.output_path
  source_code_hash               = data.archive_file.handler.output_base64sha256
  architectures                  = ["x86_64"]
  memory_size                    = 128
  timeout                        = 30
  reserved_concurrent_executions = 2

  environment {
    variables = {
      TERO_ENVIRONMENT = var.environment
      EXPECTED_ACCOUNT = var.account_id
      EXPECTED_REGION  = var.region
      ALARM_NAMES      = jsonencode(local.alarm_names)
      TOPIC_ARN        = aws_sns_topic.operations.arn
      DASHBOARD_NAME   = "${local.name}-operations"
    }
  }
  logging_config {
    log_format            = "JSON"
    application_log_level = "INFO"
    system_log_level      = "WARN"
    log_group             = aws_cloudwatch_log_group.handler.name
  }
  dead_letter_config {
    target_arn = aws_sqs_queue.failed_events.arn
  }
}

resource "aws_lambda_function_event_invoke_config" "handler" {
  function_name                = aws_lambda_function.handler.function_name
  maximum_event_age_in_seconds = 3600
  maximum_retry_attempts       = 2
}

resource "aws_lambda_permission" "alarm" {
  for_each       = local.alarm_arns
  statement_id   = "CloudWatch-${each.key}"
  action         = "lambda:InvokeFunction"
  function_name  = aws_lambda_function.handler.function_name
  principal      = "lambda.alarms.cloudwatch.amazonaws.com"
  source_account = var.account_id
  source_arn     = each.value
}

resource "aws_cloudwatch_metric_alarm" "resources" {
  for_each            = local.alarms
  alarm_name          = local.alarm_names[each.key]
  alarm_description   = "Tero Prod: ${each.value.metric} >= ${each.value.threshold}% en 2 de 3 minutos. Ver docs/observability.md#${each.key}."
  namespace           = "AWS/ECS"
  metric_name         = each.value.metric
  statistic           = "Average"
  period              = 60
  evaluation_periods  = 3
  datapoints_to_alarm = 2
  threshold           = each.value.threshold
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  dimensions = {
    ClusterName = var.cluster_name
    ServiceName = var.service_name
  }
  alarm_actions = [aws_lambda_function.handler.arn]
  ok_actions    = [aws_lambda_function.handler.arn]

  depends_on = [aws_lambda_permission.alarm, aws_lambda_function_event_invoke_config.handler]
}

resource "aws_cloudwatch_query_definition" "http" {
  name            = "${local.name}/http-by-service"
  log_group_names = [var.application_logs]
  query_string    = "filter event = 'http_request' | stats count(*) as requests, pct(duration_ms, 95) as p95_ms by service, status | sort requests desc"
}

resource "aws_cloudwatch_query_definition" "errors" {
  name            = "${local.name}/errors"
  log_group_names = [var.application_logs]
  query_string    = "fields @timestamp, service, environment, event, route, status, duration_ms | filter severity = 'ERROR' or severity = 'WARN' | sort @timestamp desc | limit 100"
}

output "operations" {
  description = "Identidad de los recursos para consultas, pruebas de entrega y recuperacion de eventos fallidos."
  value = {
    dashboard_name = aws_cloudwatch_dashboard.operations.dashboard_name
    alarm_names    = local.alarm_names
    lambda_name    = aws_lambda_function.handler.function_name
    lambda_logs    = aws_cloudwatch_log_group.handler.name
    topic_arn      = aws_sns_topic.operations.arn
    failure_queue  = aws_sqs_queue.failed_events.url
  }
}
