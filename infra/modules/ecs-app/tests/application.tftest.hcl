mock_provider "aws" {}

variables {
  environment        = "dev"
  account_id         = "975050188085"
  region             = "us-east-1"
  cluster_name       = "tero-dev"
  execution_role_arn = "arn:aws:iam::975050188085:role/LabRole"
  release_commit     = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  initialization_sql = "CREATE DATABASE catalogdb;"
  images = {
    admin    = "docker.io/example/tero-admin@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    catalog  = "docker.io/example/tero-catalog@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    cart     = "docker.io/example/tero-cart@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    checkout = "docker.io/example/tero-checkout@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    orders   = "docker.io/example/tero-orders@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    ui       = "docker.io/example/tero-ui@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
  }
}

run "single_writer_and_environment_placement" {
  command = plan
  assert {
    condition = (
      aws_ecs_service.app.desired_count == 1 &&
      aws_ecs_service.app.deployment_minimum_healthy_percent == 0 &&
      aws_ecs_service.app.deployment_maximum_percent == 100 &&
      aws_ecs_task_definition.app.network_mode == "bridge" &&
      length(jsondecode(aws_ecs_task_definition.app.container_definitions)) == 8
    )
    error_message = "Una unica tarea debe detenerse antes de iniciar su reemplazo, conservando los ocho contenedores."
  }
  assert {
    condition     = alltrue([for constraint in aws_ecs_service.app.placement_constraints : constraint.expression == "attribute:environment == dev"])
    error_message = "La tarea solo puede ir a un host de su ambiente."
  }
  assert {
    condition = alltrue([for container in jsondecode(aws_ecs_task_definition.app.container_definitions) :
      length([for entry in container.environment : entry if entry.name == "TERO_ENVIRONMENT" && entry.value == "dev"]) == 1
    ])
    error_message = "Cada contenedor debe identificar el ambiente sin depender de valores de desarrollo."
  }
}

run "persistent_paths_and_short_log_retention" {
  command = plan
  assert {
    condition = (
      toset([for volume in aws_ecs_task_definition.app.volume : volume.host_path]) == toset(["/srv/tero/postgres", "/srv/tero/redis"]) &&
      aws_cloudwatch_log_group.app.retention_in_days == 3
    )
    error_message = "Los datos deben permanecer en el EBS y los logs tener retencion acotada."
  }
}
