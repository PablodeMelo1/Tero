variable "environment" {
  type = string
  validation {
    condition     = var.environment == "prod"
    error_message = "Esta etapa solo agrega recursos operativos a Prod."
  }
}

variable "account_id" {
  type = string
}

variable "region" {
  type = string
}

variable "cluster_name" {
  type = string
}

variable "service_name" {
  type = string
}

variable "instance_id" {
  type = string
}

variable "application_logs" {
  type = string
}

variable "lambda_role_arn" {
  description = "LabRole existente: debe confiar en Lambda y permitir Logs, SNS/KMS y SQS. No se modifica IAM."
  type        = string
}

variable "thresholds" {
  type    = object({ cpu = number, memory = number })
  default = { cpu = 80, memory = 85 }
  validation {
    condition     = alltrue([for threshold in values(var.thresholds) : threshold > 0 && threshold <= 100])
    error_message = "Los umbrales deben ser mayores que cero y como maximo 100 por ciento."
  }
}
