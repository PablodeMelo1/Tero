terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}

variable "name" {
  type        = string
  description = "Prefijo de recursos de red."
}

variable "cidr" {
  type        = string
  description = "CIDR IPv4 de la VPC."
}

variable "subnet_cidr" {
  type        = string
  description = "CIDR de la subred del host."
}

variable "availability_zone" {
  type        = string
  description = "Zona fijada por el caller; no elegir de una lista que pueda crecer."
}

data "aws_availability_zones" "available" {
  state = "available"

  filter {
    name   = "zone-name"
    values = [var.availability_zone]
  }
}

resource "aws_vpc" "this" {
  #checkov:skip=CKV2_AWS_11:Los flow logs y sus permisos de Academy se incorporarán con observabilidad; esta base no envía tráfico de aplicación.
  cidr_block           = var.cidr
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = var.name }
}

resource "aws_default_security_group" "closed" {
  vpc_id = aws_vpc.this.id
  tags   = { Name = "${var.name}-default-closed" }
}

resource "aws_subnet" "host" {
  vpc_id                  = aws_vpc.this.id
  cidr_block              = var.subnet_cidr
  availability_zone       = data.aws_availability_zones.available.names[0]
  map_public_ip_on_launch = false
  tags                    = { Name = "${var.name}-host" }
}

resource "aws_internet_gateway" "this" {
  vpc_id = aws_vpc.this.id
  tags   = { Name = var.name }
}

resource "aws_route_table" "host" {
  vpc_id = aws_vpc.this.id
  tags   = { Name = "${var.name}-host" }
}

resource "aws_route" "internet" {
  route_table_id         = aws_route_table.host.id
  destination_cidr_block = "0.0.0.0/0"
  gateway_id             = aws_internet_gateway.this.id
}

resource "aws_route_table_association" "host" {
  subnet_id      = aws_subnet.host.id
  route_table_id = aws_route_table.host.id
}

output "vpc_id" {
  value       = aws_vpc.this.id
  description = "Identificador de la VPC del ambiente."
}

output "subnet_id" {
  value       = aws_subnet.host.id
  description = "Subred conectada al Internet Gateway, sin asignación automática de IP pública."
  depends_on  = [aws_route.internet, aws_route_table_association.host]
}

output "availability_zone" {
  value       = aws_subnet.host.availability_zone
  description = "Zona a compartir entre EC2 y su disco persistente."
}
