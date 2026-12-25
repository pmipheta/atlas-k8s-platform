variable "project_name" {
  description = "Project name used for tags and resource names."
  type        = string
  default     = "atlas-k8s-platform"

  validation {
    condition     = can(regex("^[a-z0-9-]+$", var.project_name))
    error_message = "project_name must contain only lowercase letters, numbers, and hyphens."
  }
}

variable "environment" {
  description = "Purpose of this deployment. Atlas is a cost-constrained learning environment, not production."
  type        = string
  default     = "learning"

  validation {
    condition     = can(regex("^[a-z0-9-]+$", var.environment))
    error_message = "environment must contain only lowercase letters, numbers, and hyphens."
  }
}

variable "vpc_cidr" {
  description = "Private IPv4 range for the Atlas VPC."
  type        = string
  default     = "10.42.0.0/16"

  validation {
    condition     = can(cidrnetmask(var.vpc_cidr))
    error_message = "vpc_cidr must be a valid IPv4 CIDR block."
  }
}
variable "eks_cluster_version" {
  description = "EKS Kubernetes control-plane and managed node-group version. The local chart was verified on Kubernetes 1.36."
  type        = string
  default     = "1.36"
}

variable "eks_node_instance_type" {
  description = "Graviton EC2 instance type for the initial managed node group. Must be permitted by the account plan; t4g.small is free-tier-eligible in this account."
  type        = string
  default     = "t4g.small"

  validation {
    condition     = can(regex("^t4g\\.", var.eks_node_instance_type))
    error_message = "Use a t4g Graviton instance type compatible with the ARM64 AMI in this initial configuration."
  }
}

variable "eks_node_desired_size" {
  description = "Initial and desired worker-node count."
  type        = number
  default     = 2
}

variable "eks_node_min_size" {
  description = "Minimum worker-node count for the managed node group."
  type        = number
  default     = 2
}

variable "eks_node_max_size" {
  description = "Maximum worker-node count for the managed node group."
  type        = number
  default     = 2
}

variable "eks_node_disk_size_gib" {
  description = "gp3 root disk size in GiB for each worker node."
  type        = number
  default     = 20
}
variable "eks_admin_role_name" {
  description = "Existing IAM role path and name after role/ for the operator login. This account places AccountFullAccessRole under /managed/."
  type        = string
  default     = "managed/AccountFullAccessRole"
}


variable "rds_engine_version" {
  description = "PostgreSQL engine version offered by RDS in Sydney."
  type        = string
  default     = "17.7"

  validation {
    condition     = can(regex("^17\\.[0-9]+$", var.rds_engine_version))
    error_message = "This initial configuration allows supported PostgreSQL 17 minor versions only."
  }
}

variable "rds_instance_class" {
  description = "Small RDS Graviton class. db.t4g.micro is the lowest-cost default; account eligibility must still be confirmed before creation."
  type        = string
  default     = "db.t4g.micro"

  validation {
    condition     = contains(["db.t4g.micro", "db.t4g.small", "db.t4g.medium"], var.rds_instance_class)
    error_message = "This cost guardrail allows only db.t4g.micro, db.t4g.small, or db.t4g.medium."
  }
}

variable "rds_allocated_storage_gib" {
  description = "Encrypted gp3 storage allocated to the single-AZ RDS instance."
  type        = number
  default     = 20
  validation {
    condition     = var.rds_allocated_storage_gib >= 20 && var.rds_allocated_storage_gib <= 100
    error_message = "Keep the initial RDS storage between 20 and 100 GiB to bound cost."
  }
}

variable "rds_backup_retention_days" {
  description = "Automated backup retention window for restore exercises. This Free Plan account allows at most 1 day."
  type        = number
  default     = 1
  validation {
    condition     = var.rds_backup_retention_days == 1
    error_message = "This account is on the Free Plan, which allows RDS automated backup retention of at most 1 day. Change this guardrail only after an approved plan change."
  }
}

variable "rds_database_name" {
  description = "Initial PostgreSQL application database name."
  type        = string
  default     = "atlas"
  validation {
    condition     = can(regex("^[a-z][a-z0-9_]{0,62}$", var.rds_database_name))
    error_message = "Database name must start with a lowercase letter and contain lowercase letters, digits, or underscores."
  }
}

variable "rds_master_username" {
  description = "RDS master username. The password is managed by RDS in Secrets Manager, not Terraform."
  type        = string
  default     = "atlas_admin"
  validation {
    condition     = can(regex("^[a-z][a-z0-9_]{2,31}$", var.rds_master_username))
    error_message = "Master username must be 3-32 lowercase letters, digits, or underscores and start with a letter."
  }
}


variable "atlas_app_namespace" {
  description = "Namespace of the Atlas Incident API ServiceAccount used by the Pod Identity association."
  type        = string
  default     = "atlas"
}

variable "atlas_app_service_account" {
  description = "Kubernetes ServiceAccount name for release atlas with chart atlas-incident-api. Must match Helm serviceAccountName."
  type        = string
  default     = "atlas-atlas-incident-api"
}

variable "atlas_migration_service_account" {
  description = "Dedicated ServiceAccount for the short-lived database migration Job."
  type        = string
  default     = "atlas-db-migrator"
}

variable "atlas_runtime_db_username" {
  description = "Restricted PostgreSQL runtime role created by db_migrate; must not be an RDS administrative account."
  type        = string
  default     = "atlas_runtime"

  validation {
    condition     = can(regex("^[a-z][a-z0-9_]{1,62}$", var.atlas_runtime_db_username)) && var.atlas_runtime_db_username != "atlas_admin"
    error_message = "atlas_runtime_db_username must be a lowercase restricted role name and must not be atlas_admin."
  }
}

variable "rds_multi_az" {
  description = "Opt-in Multi-AZ standby for resilience verification. Increases RDS cost; default single-AZ remains the budget profile."
  type        = bool
  default     = false
}

variable "atlas_ui_username" {
  description = "Operator console Basic authentication username stored in the generated login secret."
  type        = string
  default     = "atlas-operator"
  validation {
    condition     = can(regex("^[A-Za-z0-9._-]{1,64}$", var.atlas_ui_username))
    error_message = "atlas_ui_username must be 1-64 letters, digits, dot, underscore, or hyphen."
  }
}
