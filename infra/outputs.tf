output "environment" {
  description = "Ambiente de este estado remoto."
  value       = var.environment
}

output "observability" {
  description = "Dashboard, alarmas, Lambda, SNS y cola de fallos; null hasta habilitar observabilidad."
  value       = length(module.observability) == 1 ? module.observability[0].operations : null
}

output "application" {
  description = "Servicio, revision y logs de Tero; null mientras la aplicacion no este habilitada."
  value = var.enable_application ? {
    service_name        = module.application[0].service_name
    task_definition_arn = module.application[0].task_definition_arn
    log_group_name      = module.application[0].log_group_name
    commit              = var.application_commit
  } : null
}

output "account_id" {
  description = "Cuenta verificada por el provider y por los comandos operativos."
  value       = data.aws_caller_identity.current.account_id
}

output "region" {
  description = "Región donde se creó el ambiente."
  value       = var.aws_region
}

output "cluster_name" {
  description = "Clúster ECS para los próximos despliegues de Tero."
  value       = module.host.cluster_name
}

output "instance_id" {
  description = "EC2 administrada; null mientras enable_compute sea false."
  value       = module.host.instance_id
}

output "data_volume_id" {
  description = "Disco persistente de datos; conservar al apagar o reemplazar la capacidad."
  value       = module.host.data_volume_id
}

output "network" {
  description = "VPC, subred y zona del ambiente. No hay NAT ni balanceador."

  value = {
    vpc_id            = module.network.vpc_id
    subnet_id         = module.network.subnet_id
    availability_zone = module.network.availability_zone
  }
}

output "task_role_arn" {
  description = "Nombre heredado: LabRole se utiliza como execution role, sin conceder un task role a los contenedores."
  value       = data.aws_iam_role.lab.arn
}
