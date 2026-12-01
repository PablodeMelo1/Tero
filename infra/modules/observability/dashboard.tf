resource "aws_cloudwatch_dashboard" "operations" {
  dashboard_name = "${local.name}-operations"
  dashboard_body = jsonencode({
    start          = "-PT3H"
    periodOverride = "inherit"
    widgets        = [
      {
        type       = "text", x = 0, y = 0, width = 24, height = 3
        properties = {
          markdown = "# Tero Prod\nCPU y memoria pertenecen al servicio ECS completo, relativo a sus reservas. Los ocho contenedores comparten una tarea. La ausencia de datos al apagar Academy no demuestra salud. Logs HTTP excluyen healthchecks y datos personales. Ver docs/observability.md."
        }
      },
      {
        type       = "metric", x = 0, y = 3, width = 12, height = 6
        properties = {
          title   = "Uso del servicio ECS (%)", region = var.region, period = 60, stat = "Average"
          metrics = [for metric in ["CPUUtilization", "MemoryUtilization"] :
            ["AWS/ECS", metric, "ClusterName", var.cluster_name, "ServiceName", var.service_name]
          ]
          view = "timeSeries"
        }
      },
      {
        type       = "metric", x = 12, y = 3, width = 12, height = 6
        properties = {
          title   = "Red EC2 (bytes por 5 minutos)", region = var.region, period = 300, stat = "Sum"
          metrics = [for metric in ["NetworkIn", "NetworkOut"] :
            ["AWS/EC2", metric, "InstanceId", var.instance_id]
          ]
          view = "timeSeries"
        }
      },
      {
        type       = "alarm", x = 0, y = 9, width = 12, height = 4
        properties = { title = "Alarmas de recursos", alarms = values(local.alarm_arns) }
      },
      {
        type       = "metric", x = 12, y = 9, width = 12, height = 4
        properties = {
          title   = "Procesamiento Lambda y fallos pendientes", region = var.region, period = 300, stat = "Sum"
          metrics = [
            ["AWS/Lambda", "Invocations", "FunctionName", aws_lambda_function.handler.function_name],
            ["AWS/Lambda", "Errors", "FunctionName", aws_lambda_function.handler.function_name],
            ["AWS/Lambda", "DeadLetterErrors", "FunctionName", aws_lambda_function.handler.function_name],
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", aws_sqs_queue.failed_events.name, { stat = "Maximum" }]
          ]
          view = "timeSeries"
        }
      },
      {
        type       = "log", x = 0, y = 13, width = 12, height = 6
        properties = {
          title = "Solicitudes HTTP por servicio (excluye healthchecks)", region = var.region, view = "timeSeries"
          query = "SOURCE '${var.application_logs}' | filter event = 'http_request' | stats count(*) as requests by bin(5m), service"
        }
      },
      {
        type       = "log", x = 12, y = 13, width = 12, height = 6
        properties = {
          title = "Latencia HTTP p95 por servicio (ms)", region = var.region, view = "timeSeries"
          query = "SOURCE '${var.application_logs}' | filter event = 'http_request' | stats pct(duration_ms, 95) as p95_ms by bin(5m), service"
        }
      },
      {
        type       = "log", x = 0, y = 19, width = 24, height = 6
        properties = {
          title = "Errores y rechazos recientes", region = var.region, view = "table"
          query = "SOURCE '${var.application_logs}' | fields @timestamp, service, event, route, status | filter severity = 'ERROR' or severity = 'WARN' | sort @timestamp desc | limit 50"
        }
      }
    ]
  })
}
