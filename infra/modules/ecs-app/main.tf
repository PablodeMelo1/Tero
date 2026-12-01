terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}

locals {
  parameter_prefix = "arn:aws:ssm:${var.region}:${var.account_id}:parameter/tero/${var.environment}"
  containers = jsonencode([for container in jsondecode(templatefile("${path.module}/containers.json.tftpl", {
    image_admin      = var.images.admin
    image_catalog    = var.images.catalog
    image_cart       = var.images.cart
    image_checkout   = var.images.checkout
    image_orders     = var.images.orders
    image_ui         = var.images.ui
    log_group        = aws_cloudwatch_log_group.app.name
    region           = var.region
    db_password      = "${local.parameter_prefix}/db-password"
    admin_password   = "${local.parameter_prefix}/admin-password"
    admin_jwt_secret = "${local.parameter_prefix}/admin-jwt-secret"
    init_sql_base64  = base64encode(var.initialization_sql)
    })) : merge(container, {
    environment = concat(container.environment, [
      { name = "TERO_ENVIRONMENT", value = var.environment }
    ])
  })])
}

resource "aws_cloudwatch_log_group" "app" {
  #checkov:skip=CKV_AWS_158:Cifrado administrado por CloudWatch; no crear una CMK de pago en Academy.
  #checkov:skip=CKV_AWS_338:Retencion de tres dias para validacion economica; ampliar con observabilidad de Prod.
  name              = "/tero/${var.environment}/application"
  retention_in_days = 3
}

resource "aws_ecs_task_definition" "app" {
  #checkov:skip=CKV_AWS_336:Los seis microservicios tienen raiz de solo lectura; las imagenes oficiales de PostgreSQL y Redis necesitan escritura durante su inicializacion.
  family                   = "tero-${var.environment}"
  requires_compatibilities = ["EC2"]
  network_mode             = "bridge"
  execution_role_arn       = var.execution_role_arn
  container_definitions    = local.containers
  skip_destroy             = true

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  volume {
    name      = "postgres"
    host_path = "/srv/tero/postgres"
  }
  volume {
    name      = "redis"
    host_path = "/srv/tero/redis"
  }

  tags = { ReleaseCommit = var.release_commit }
}

resource "aws_ecs_service" "app" {
  name                               = "tero-${var.environment}"
  cluster                            = var.cluster_name
  task_definition                    = aws_ecs_task_definition.app.arn
  launch_type                        = "EC2"
  desired_count                      = 1
  deployment_minimum_healthy_percent = 0
  deployment_maximum_percent         = 100
  wait_for_steady_state              = true
  enable_ecs_managed_tags            = true
  propagate_tags                     = "TASK_DEFINITION"

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  placement_constraints {
    type       = "memberOf"
    expression = "attribute:environment == ${var.environment}"
  }

  timeouts {
    create = "20m"
    update = "20m"
  }

  lifecycle {
    prevent_destroy = true
  }
}

output "service_name" {
  value = aws_ecs_service.app.name
}

output "task_definition_arn" {
  value = aws_ecs_task_definition.app.arn
}

output "log_group_name" {
  value = aws_cloudwatch_log_group.app.name
}
