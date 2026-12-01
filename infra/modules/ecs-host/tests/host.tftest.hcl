mock_provider "aws" {}

variables {
  name                  = "tero-dev"
  environment           = "dev"
  enabled               = true
  instance_type         = "t3.medium"
  ami_id                = "ami-0123456789abcdef0"
  instance_profile_name = "LabInstanceProfile"
  vpc_id                = "vpc-0123456789abcdef0"
  subnet_id             = "subnet-0123456789abcdef0"
  availability_zone     = "us-east-1a"
  operator_cidrs        = []
}

run "preserve_security_and_cost_controls" {
  command = plan
  assert {
    condition     = aws_instance.this[0].associate_public_ip_address
    error_message = "El primer lanzamiento debe solicitar IPv4; ignorar el atributo tras crear no debe quitar su asignacion inicial."
  }
  assert {
    condition     = aws_instance.this[0].credit_specification[0].cpu_credits == "standard"
    error_message = "No habilitar facturación de créditos CPU Unlimited."
  }
  assert {
    condition     = aws_instance.this[0].metadata_options[0].http_tokens == "required"
    error_message = "La instancia debe exigir IMDSv2."
  }
  assert {
    condition     = aws_instance.this[0].root_block_device[0].encrypted && aws_ebs_volume.data[0].encrypted
    error_message = "Los dos discos deben estar cifrados."
  }
  assert {
    condition     = length(aws_vpc_security_group_ingress_rule.ui) == 0 && length(aws_vpc_security_group_ingress_rule.admin) == 0
    error_message = "Sin CIDR de operador no debe abrirse el ingreso."
  }
}

run "restrict_operator_to_application_ports" {
  command = plan
  variables {
    operator_cidrs = ["192.0.2.10/32"]
  }
  assert {
    condition = (
      aws_vpc_security_group_ingress_rule.ui["192.0.2.10/32"].from_port == 8080 &&
      aws_vpc_security_group_ingress_rule.admin["192.0.2.10/32"].from_port == 8081
    )
    error_message = "El operador solo debe acceder a los puertos previstos para UI y Admin."
  }
}
