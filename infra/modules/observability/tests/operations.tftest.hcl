mock_provider "aws" {}
mock_provider "archive" {}

variables {
  environment      = "prod"
  account_id       = "975050188085"
  region           = "us-east-1"
  cluster_name     = "tero-prod"
  service_name     = "tero-prod"
  instance_id      = "i-0123456789abcdef0"
  application_logs = "/tero/prod/application"
  lambda_role_arn  = "arn:aws:iam::975050188085:role/LabRole"
}

run "alarms_use_real_ecs_metrics_and_allow_planned_shutdown" {
  command = plan
  assert {
    condition = length(aws_cloudwatch_metric_alarm.resources) == 2 && alltrue([
      for alarm in aws_cloudwatch_metric_alarm.resources :
      alarm.namespace == "AWS/ECS" && alarm.period == 60 &&
      alarm.datapoints_to_alarm == 2 && alarm.evaluation_periods == 3 &&
      alarm.treat_missing_data == "notBreaching" &&
      alarm.dimensions == tomap({ ClusterName = "tero-prod", ServiceName = "tero-prod" })
    ])
    error_message = "Las dos alarmas deben observar ECS Prod en 2 de 3 minutos y tolerar el apagado Academy."
  }
  assert {
    condition = (
      aws_cloudwatch_metric_alarm.resources["cpu"].threshold == 80 &&
      aws_cloudwatch_metric_alarm.resources["memory"].threshold == 85 &&
      aws_cloudwatch_metric_alarm.resources["cpu"].metric_name == "CPUUtilization" &&
      aws_cloudwatch_metric_alarm.resources["memory"].metric_name == "MemoryUtilization"
    )
    error_message = "Conservar umbrales y nombres de metricas defendibles."
  }
}

run "only_expected_alarms_can_invoke_labrole_lambda" {
  command = plan
  assert {
    condition = alltrue([for permission in aws_lambda_permission.alarm :
      permission.principal == "lambda.alarms.cloudwatch.amazonaws.com" &&
      permission.source_account == "975050188085" &&
      contains(values(local.alarm_arns), permission.source_arn)
    ])
    error_message = "La funcion solo debe aceptar las alarmas concretas de esta cuenta y region."
  }
  assert {
    condition = (
      aws_lambda_function.handler.role == var.lambda_role_arn &&
      aws_lambda_function.handler.reserved_concurrent_executions == 2 &&
      aws_lambda_function_event_invoke_config.handler.maximum_retry_attempts == 2 &&
      aws_cloudwatch_log_group.handler.retention_in_days == 14 &&
      aws_sqs_queue.failed_events.sqs_managed_sse_enabled &&
      aws_sqs_queue.failed_events.message_retention_seconds == 86400 &&
      aws_sns_topic.operations.kms_master_key_id == "alias/aws/sns"
    )
    error_message = "Reutilizar LabRole, cifrar avisos y fallos, y acotar concurrencia, retencion y reintentos."
  }
}

run "dashboard_includes_each_operational_signal" {
  command = plan
  assert {
    condition = (
      aws_cloudwatch_dashboard.operations.dashboard_name == "tero-prod-operations" &&
      length(jsondecode(aws_cloudwatch_dashboard.operations.dashboard_body).widgets) == 8
    )
    error_message = "El dashboard debe identificar Prod y conservar ocho paneles operativos."
  }
}

run "reject_disabled_or_unbounded_thresholds" {
  command = plan
  variables {
    thresholds = { cpu = 0, memory = 101 }
  }
  expect_failures = [var.thresholds]
}
