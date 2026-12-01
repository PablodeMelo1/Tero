mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = { account_id = "975050188085" }
  }
  mock_data "aws_iam_role" {
    defaults = { arn = "arn:aws:iam::975050188085:role/LabRole" }
  }
  mock_data "aws_availability_zones" {
    defaults = { names = ["us-east-1a"] }
  }
}
mock_provider "archive" {}

variables {
  environment             = "dev"
  expected_account_id     = "975050188085"
  vpc_cidr                = "10.10.0.0/16"
  application_environment = "dev"
  application_commit      = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  application_images = {
    admin    = "docker.io/example/tero-admin@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    catalog  = "docker.io/example/tero-catalog@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    cart     = "docker.io/example/tero-cart@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    checkout = "docker.io/example/tero-checkout@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    orders   = "docker.io/example/tero-orders@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
    ui       = "docker.io/example/tero-ui@sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
  }
}

run "no_compute_by_default" {
  command = plan
  assert {
    condition     = module.host.instance_id == null && module.host.data_volume_id == null
    error_message = "La base no debe crear cómputo ni discos de datos por defecto."
  }
  assert {
    condition     = output.application == null
    error_message = "La base no debe desplegar la aplicacion sin una release explicita."
  }
  assert {
    condition     = output.network.availability_zone == "us-east-1a"
    error_message = "La zona debe conservar la ubicacion de las subredes y discos existentes."
  }
}

run "test_has_its_own_identity" {
  command = plan
  variables {
    environment = "test"
    vpc_cidr    = "10.20.0.0/16"
  }
  assert {
    condition     = output.environment == "test"
    error_message = "El estado debe identificar el ambiente seleccionado."
  }
}

run "prod_has_its_own_identity" {
  command = plan
  variables {
    environment = "prod"
    vpc_cidr    = "10.30.0.0/16"
  }
  assert {
    condition     = output.environment == "prod" && module.host.instance_id == null
    error_message = "Prod debe conservar su identidad sin arrancar una máquina."
  }
}

run "reject_public_operator_range" {
  command = plan
  variables {
    operator_cidrs = ["0.0.0.0/0"]
  }
  expect_failures = [var.operator_cidrs]
}

run "observability_is_opt_in" {
  command = plan
  assert {
    condition     = output.observability == null
    error_message = "La base no debe crear dashboard, alarmas ni Lambda sin activacion explicita."
  }
}

run "observability_requires_running_application_in_prod" {
  command = plan
  variables {
    enable_observability = true
  }
  expect_failures = [var.enable_observability]
}

run "require_pinned_ami_for_compute" {
  command = plan
  variables {
    enable_compute = true
  }
  expect_failures = [var.ami_id]
}

run "reject_unapproved_region" {
  command = plan
  variables {
    aws_region = "eu-west-1"
  }
  expect_failures = [var.aws_region]
}

run "application_requires_compute" {
  command = plan
  variables {
    enable_application = true
  }
  expect_failures = [var.enable_application]
}

run "application_rejects_wrong_environment_or_mutable_images" {
  command = plan
  variables {
    enable_compute          = true
    ami_id                  = "ami-040d19cc6b35e31c9"
    enable_application      = true
    application_environment = "prod"
    application_commit      = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
    application_images = {
      admin    = "docker.io/example/tero-admin:latest"
      catalog  = "docker.io/example/tero-catalog:latest"
      cart     = "docker.io/example/tero-cart:latest"
      checkout = "docker.io/example/tero-checkout:latest"
      orders   = "docker.io/example/tero-orders:latest"
      ui       = "docker.io/example/tero-ui:latest"
    }
  }
  expect_failures = [var.application_environment, var.application_images]
}
