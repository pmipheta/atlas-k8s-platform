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
