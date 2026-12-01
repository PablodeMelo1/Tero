variable "environment" {
  type = string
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

variable "execution_role_arn" {
  type        = string
  description = "LabRole existente para obtener secretos; no se concede un task role a la aplicacion."
}

variable "release_commit" {
  type = string
}

variable "images" {
  type = map(string)
}

variable "initialization_sql" {
  type        = string
  description = "SQL del repositorio; sin credenciales y solo para el primer inicio de PostgreSQL."
}
