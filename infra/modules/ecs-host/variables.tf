variable "name" {
  type        = string
  description = "Nombre del host y del clúster."
}
variable "environment" {
  type        = string
  description = "Ambiente para el atributo ECS de colocación."
}
variable "enabled" {
  type        = bool
  description = "Crear cómputo solo tras revisar el plan; false no es un interruptor de apagado."
}
variable "instance_type" {
  type        = string
  description = "Tipo de EC2 x86_64."
}
variable "ami_id" {
  type        = string
  description = "AMI ECS-optimized AL2023 x86_64 fijada por el operador."
  nullable    = true
}
variable "instance_profile_name" {
  type        = string
  description = "LabInstanceProfile existente; no se crean roles IAM."
}
variable "vpc_id" {
  type        = string
  description = "VPC del ambiente."
}
variable "subnet_id" {
  type        = string
  description = "Subred del host."
}
variable "availability_zone" {
  type        = string
  description = "Zona común de EC2 y EBS."
}
variable "operator_cidrs" {
  type        = set(string)
  description = "CIDR autorizados para HTTP de UI/Admin durante las pruebas; vacío cierra el ingreso."
}
