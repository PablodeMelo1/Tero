terraform {
  required_providers {
    aws = {
      source = "hashicorp/aws"
    }
  }
}

resource "aws_ecs_cluster" "this" {
  #checkov:skip=CKV_AWS_65:Container Insights tiene costo adicional; esta base no despliega servicios y la observabilidad se implementará antes de cerrar Prod.
  #checkov:skip=CKV_AWS_223:ECS Exec no está habilitado en esta etapa; la administración del host será mediante Session Manager.
  name = var.name
  setting {
    name  = "containerInsights"
    value = "disabled"
  }
}

resource "aws_security_group" "host" {
  name_prefix = "${var.name}-host-"
  description = "Acceso limitado a UI/Admin; sin SSH ni puertos de datos."
  vpc_id      = var.vpc_id
  tags        = { Name = "${var.name}-host" }
}

resource "aws_vpc_security_group_ingress_rule" "ui" {
  for_each          = var.operator_cidrs
  security_group_id = aws_security_group.host.id
  description       = "Tienda desde el origen autorizado"
  cidr_ipv4         = each.value
  ip_protocol       = "tcp"
  from_port         = 8080
  to_port           = 8080
}

resource "aws_vpc_security_group_ingress_rule" "admin" {
  for_each          = var.operator_cidrs
  security_group_id = aws_security_group.host.id
  description       = "Administracion desde el origen autorizado"
  cidr_ipv4         = each.value
  ip_protocol       = "tcp"
  from_port         = 8081
  to_port           = 8081
}

resource "aws_vpc_security_group_egress_rule" "https" {
  security_group_id = aws_security_group.host.id
  description       = "ECS, SSM, CloudWatch y descarga de imagenes por HTTPS"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_ebs_volume" "data" {
  #checkov:skip=CKV_AWS_189:Cifrado con la clave administrada aws/ebs para evitar una CMK de pago; el laboratorio no permite roles propios.
  #checkov:skip=CKV2_AWS_9:El backup automatizado aún no forma parte de esta base; no alojar datos únicos antes de implementar y probar backups.
  count             = var.enabled ? 1 : 0
  availability_zone = var.availability_zone
  size              = 10
  type              = "gp3"
  encrypted         = true
  tags              = { Name = "${var.name}-data" }
  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_instance" "this" {
  #checkov:skip=CKV_AWS_88:Una IPv4 dinamica evita NAT y ALB; el ingreso solo permite CIDR de operadores y no hay SSH ni puertos DB/Redis.
  #checkov:skip=CKV_AWS_126:Monitoreo EC2 basico para el presupuesto Academy; el monitoreo detallado se evaluara con observabilidad.
  count                       = var.enabled ? 1 : 0
  ami                         = var.ami_id
  instance_type               = var.instance_type
  subnet_id                   = var.subnet_id
  vpc_security_group_ids      = [aws_security_group.host.id]
  iam_instance_profile        = var.instance_profile_name
  associate_public_ip_address = true
  ebs_optimized               = true
  monitoring                  = false
  user_data_replace_on_change = true

  user_data = templatefile("${path.module}/user-data.sh.tftpl", {
    cluster     = aws_ecs_cluster.this.name
    environment = var.environment
    volume_id   = replace(aws_ebs_volume.data[0].id, "-", "")
  })

  root_block_device {
    volume_size           = 30
    volume_type           = "gp3"
    encrypted             = true
    delete_on_termination = true
  }

  credit_specification {
    cpu_credits = "standard"
  }

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
    instance_metadata_tags      = "disabled"
  }

  tags = { Name = var.name }

  # Al detener EC2 se libera la IPv4 y el provider lee false en este atributo.
  # Mantener su asignacion al crear; verificar la IP real despues de encender.
  lifecycle {
    prevent_destroy = true
    ignore_changes  = [associate_public_ip_address]
    precondition {
      condition     = var.ami_id != null
      error_message = "Fijar una AMI ECS-optimized AL2023 x86_64 antes de crear el host."
    }
  }
}

resource "aws_volume_attachment" "data" {
  count                          = var.enabled ? 1 : 0
  device_name                    = "/dev/sdf"
  volume_id                      = aws_ebs_volume.data[0].id
  instance_id                    = aws_instance.this[0].id
  stop_instance_before_detaching = true
}

output "cluster_name" {
  value       = aws_ecs_cluster.this.name
  description = "Nombre del clúster ECS del ambiente."
}

output "instance_id" {
  value       = try(aws_instance.this[0].id, null)
  description = "Host EC2, o null cuando todavía no se habilitó cómputo."
}

output "data_volume_id" {
  value       = try(aws_ebs_volume.data[0].id, null)
  description = "Disco persistente, o null cuando todavía no se habilitó cómputo."
}
