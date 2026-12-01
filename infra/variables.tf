variable "environment" {
  description = "Ambiente que tiene su propio estado, red, clúster y datos."
  type        = string
  validation {
    condition     = contains(["dev", "test", "prod"], var.environment)
    error_message = "El ambiente debe ser dev, test o prod."
  }
}

variable "expected_account_id" {
  description = "Cuenta Academy autorizada; impide aplicar en la cuenta runserver de Vocareum."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.expected_account_id))
    error_message = "La cuenta debe contener 12 dígitos."
  }
}

variable "aws_region" {
  description = "Región habilitada por el laboratorio."
  type        = string
  default     = "us-east-1"
  validation {
    condition     = contains(["us-east-1", "us-west-2"], var.aws_region)
    error_message = "Academy permite us-east-1 o us-west-2."
  }
}

variable "vpc_cidr" {
  description = "Red IPv4 del ambiente; cada tfvars utiliza un rango diferente."
  type        = string
  validation {
    condition     = can(cidrnetmask(var.vpc_cidr)) && can(cidrsubnet(var.vpc_cidr, 4, 0))
    error_message = "Usar un CIDR IPv4 con espacio para crear una subred."
  }
}

variable "enable_compute" {
  description = "Crear la EC2 y su disco de datos. Mantener false hasta revisar el plan con costos. No sirve para apagar una EC2 existente."
  type        = bool
  default     = false
}

variable "instance_type" {
  description = "Capacidad x86_64 permitida para el laboratorio; comprobar su consumo real."
  type        = string
  default     = "t3.medium"
  validation {
    condition     = contains(["t3.small", "t3.medium", "t3.large"], var.instance_type)
    error_message = "Elegir t3.small, t3.medium o t3.large; las imágenes actuales son amd64."
  }
}

variable "ami_id" {
  description = "AMI ECS-optimized AL2023 x86_64 fijada después de consultar SSM. Obligatoria al habilitar cómputo."
  type        = string
  default     = null
  nullable    = true
  validation {
    condition     = var.ami_id == null ? true : can(regex("^ami-[0-9a-f]{17}$", var.ami_id))
    error_message = "Usar un ID AMI válido; no usar una búsqueda automática de latest en cada apply."
  }
  validation {
    condition     = !var.enable_compute || var.ami_id != null
    error_message = "Para habilitar cómputo, fijar primero ami_id con una AMI ECS-optimized AL2023 x86_64."
  }
}

variable "operator_cidrs" {
  description = "Orígenes IPv4 autorizados a UI/Admin. Vacío por defecto; nunca se abren DB, Redis ni SSH."
  type        = set(string)
  default     = []
  validation {
    condition = alltrue([
      for cidr in var.operator_cidrs : can(cidrnetmask(cidr)) && try(tonumber(split("/", cidr)[1]) >= 24, false)
    ])
    error_message = "Usar rangos IPv4 /24 o más específicos; preferir la IP del operador con /32."
  }
}

variable "enable_application" {
  description = "Crear tareas, servicio y logs solo con una release verificada y secretos preparados."
  type        = bool
  default     = false
  validation {
    condition     = !var.enable_application || var.enable_compute
    error_message = "La aplicacion requiere enable_compute=true."
  }
}

variable "application_environment" {
  description = "Ambiente de la release preparada; impide reutilizar por accidente el archivo de otro ambiente."
  type        = string
  default     = ""
  validation {
    condition     = !var.enable_application || var.application_environment == var.environment
    error_message = "La release debe prepararse para el mismo ambiente del estado."
  }
}

variable "application_commit" {
  description = "Commit completo del manifest publicado por CI."
  type        = string
  default     = ""
  validation {
    condition     = !var.enable_application || can(regex("^[0-9a-f]{40}$", var.application_commit))
    error_message = "La release necesita un commit completo de 40 caracteres hexadecimales."
  }
}

variable "application_images" {
  description = "Exactamente las seis imagenes inmutables del manifest; sin tags ni credenciales."
  type        = map(string)
  default     = {}
  validation {
    condition = !var.enable_application || (
      toset(keys(var.application_images)) == toset(["admin", "catalog", "cart", "checkout", "orders", "ui"]) &&
      alltrue([for name, image in var.application_images : can(regex("^docker\\.io/[a-z0-9][a-z0-9_-]*/tero-${name}@sha256:[0-9a-f]{64}$", image))])
    )
    error_message = "Usar exactamente las seis imagenes Docker Hub por digest del manifest."
  }
}

variable "enable_observability" {
  description = "Dashboard, dos alarmas y Lambda/SNS en Prod. Activar tras revisar el plan y permisos de LabRole."
  type        = bool
  default     = false
  validation {
    condition     = !var.enable_observability || (var.environment == "prod" && var.enable_application)
    error_message = "La observabilidad operativa requiere la aplicacion habilitada en Prod."
  }
}

variable "observability_thresholds" {
  description = "Porcentajes CPU/memoria de ECS. Cambios temporales solo para un ensayo revisado; restaurar 80/85 al cerrar."
  type        = object({ cpu = number, memory = number })
  default     = { cpu = 80, memory = 85 }
  validation {
    condition     = alltrue([for threshold in values(var.observability_thresholds) : threshold > 0 && threshold <= 100])
    error_message = "Los umbrales deben ser mayores que cero y como maximo 100 por ciento."
  }
}
