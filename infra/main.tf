provider "aws" {
  region              = var.aws_region
  allowed_account_ids = [var.expected_account_id]

  default_tags {
    tags = {
      Project     = "Tero"
      Environment = var.environment
      ManagedBy   = "Terraform"
    }
  }
}

data "aws_caller_identity" "current" {}

data "aws_iam_role" "lab" {
  name = "LabRole"
}

data "aws_iam_instance_profile" "lab" {
  name = "LabInstanceProfile"
}

module "network" {
  source            = "./modules/network"
  name              = "tero-${var.environment}"
  cidr              = var.vpc_cidr
  subnet_cidr       = cidrsubnet(var.vpc_cidr, 4, 0)
  availability_zone = "${var.aws_region}a"
}

module "host" {
  source                = "./modules/ecs-host"
  name                  = "tero-${var.environment}"
  environment           = var.environment
  enabled               = var.enable_compute
  instance_type         = var.instance_type
  ami_id                = var.ami_id
  instance_profile_name = data.aws_iam_instance_profile.lab.name
  vpc_id                = module.network.vpc_id
  subnet_id             = module.network.subnet_id
  availability_zone     = module.network.availability_zone
  operator_cidrs        = var.operator_cidrs
}

module "application" {
  source             = "./modules/ecs-app"
  count              = var.enable_application ? 1 : 0
  environment        = var.environment
  account_id         = var.expected_account_id
  region             = var.aws_region
  cluster_name       = module.host.cluster_name
  execution_role_arn = data.aws_iam_role.lab.arn
  release_commit     = var.application_commit
  images             = var.application_images
  initialization_sql = file("${path.module}/../init-db.sql")

  # El montaje queda preparado por bootstrap; verificarlo antes del primer apply.
  depends_on = [module.host]
}

module "observability" {
  source           = "./modules/observability"
  count            = var.enable_observability && var.enable_application && var.environment == "prod" ? 1 : 0
  environment      = var.environment
  account_id       = var.expected_account_id
  region           = var.aws_region
  cluster_name     = module.host.cluster_name
  service_name     = module.application[0].service_name
  instance_id      = module.host.instance_id
  application_logs = module.application[0].log_group_name
  lambda_role_arn  = data.aws_iam_role.lab.arn
  thresholds       = var.observability_thresholds
}
