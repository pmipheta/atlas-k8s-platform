output "vpc_id" {
  description = "ID of the Atlas VPC."
  value       = aws_vpc.this.id
}

output "vpc_cidr" {
  description = "IPv4 range of the Atlas VPC."
  value       = aws_vpc.this.cidr_block
}

output "public_subnet_ids_by_az" {
  description = "Public subnet IDs keyed by availability zone."
  value       = zipmap(local.availability_zones, aws_subnet.public[*].id)
}

output "private_subnet_ids_by_az" {
  description = "Private subnet IDs keyed by availability zone."
  value       = zipmap(local.availability_zones, aws_subnet.private[*].id)
}

output "public_subnet_details" {
  description = "Public subnet IDs and CIDR ranges together, for verification."
  value = {
    for az in local.availability_zones : az => {
      subnet_id = aws_subnet.public[index(local.availability_zones, az)].id
      cidr      = aws_subnet.public[index(local.availability_zones, az)].cidr_block
    }
  }
}

output "private_subnet_details" {
  description = "Private subnet IDs and CIDR ranges together, for verification."
  value = {
    for az in local.availability_zones : az => {
      subnet_id = aws_subnet.private[index(local.availability_zones, az)].id
      cidr      = aws_subnet.private[index(local.availability_zones, az)].cidr_block
    }
  }
}

output "internet_gateway_id" {
  description = "ID of the internet gateway attached to the VPC."
  value       = aws_internet_gateway.this.id
}

output "public_route_table_id" {
  description = "Route table used by the three public subnets."
  value       = aws_route_table.public.id
}

output "private_route_table_id" {
  description = "Route table shared by the three private subnets. No NAT route exists yet."
  value       = aws_route_table.private.id
}

output "ecr_repository_name" {
  description = "Private ECR repository name for the Atlas Incident API image."
  value       = aws_ecr_repository.api.name
}

output "ecr_repository_url" {
  description = "Private ECR repository URI used for docker tag and push."
  value       = aws_ecr_repository.api.repository_url
}

output "ecr_repository_arn" {
  description = "ARN of the private ECR repository."
  value       = aws_ecr_repository.api.arn
}
# EKS and networking outputs for follow-up commands. No kubeconfig or secret is stored here.
output "eks_cluster_name" {
  description = "Name of the EKS cluster."
  value       = aws_eks_cluster.this.name
}

output "eks_cluster_version" {
  description = "Kubernetes version requested for EKS."
  value       = aws_eks_cluster.this.version
}

output "eks_cluster_endpoint" {
  description = "Public EKS API endpoint used by kubectl. Not a password."
  value       = aws_eks_cluster.this.endpoint
}

output "eks_cluster_security_group_id" {
  description = "AWS-created cluster security group."
  value       = aws_eks_cluster.this.vpc_config[0].cluster_security_group_id
}

output "eks_node_group_name" {
  description = "Managed node group name."
  value       = aws_eks_node_group.general.node_group_name
}

output "eks_node_role_arn" {
  description = "IAM role used by worker nodes."
  value       = aws_iam_role.eks_nodes.arn
}

output "nat_gateway_id" {
  description = "Single NAT gateway providing private worker egress."
  value       = aws_nat_gateway.this.id
}

output "nat_public_ip" {
  description = "Elastic IP attached to the NAT gateway."
  value       = aws_eip.nat.public_ip
}


# PostgreSQL outputs. The RDS-managed password is never an output.
output "rds_instance_identifier" {
  description = "RDS DB instance identifier for monitoring, snapshots, and cleanup."
  value       = aws_db_instance.atlas.identifier
}

output "rds_address" {
  description = "Private RDS PostgreSQL hostname for the application DATABASE_URL."
  value       = aws_db_instance.atlas.address
}

output "rds_port" {
  description = "PostgreSQL port (5432)."
  value       = aws_db_instance.atlas.port
}

output "rds_database_name" {
  description = "Initial application database name."
  value       = aws_db_instance.atlas.db_name
}

output "rds_engine_version" {
  description = "PostgreSQL engine version requested for RDS."
  value       = aws_db_instance.atlas.engine_version
}

output "rds_security_group_id" {
  description = "Dedicated RDS security group, ingress only from the EKS cluster security group."
  value       = aws_security_group.rds.id
}

output "rds_master_user_secret_arn" {
  description = "ARN of the RDS-managed Secrets Manager secret holding master credentials and connection details. Not the password itself."
  value       = aws_db_instance.atlas.master_user_secret[0].secret_arn
}


# Workload security workload identity outputs. Never includes credentials.
output "atlas_app_secret_role_arn" {
  description = "IAM role assumed via EKS Pod Identity by the Atlas application ServiceAccount; may read only the restricted runtime credential."
  value       = aws_iam_role.atlas_app_secret.arn
}

output "atlas_app_pod_identity_association_arn" {
  description = "EKS Pod Identity association for atlas/atlas-atlas-incident-api."
  value       = aws_eks_pod_identity_association.atlas_app.association_arn
}
output "atlas_runtime_db_secret_arn" {
  description = "ARN of the generated restricted atlas_runtime credential for the serving Deployment. Not the password itself."
  value       = aws_secretsmanager_secret.atlas_runtime_db.arn
}

output "atlas_db_migrator_role_arn" {
  description = "IAM role assumed only by the short-lived database migration Job ServiceAccount."
  value       = aws_iam_role.atlas_db_migrator.arn
}

output "atlas_db_migrator_pod_identity_association_arn" {
  description = "EKS Pod Identity association for atlas/atlas-db-migrator."
  value       = aws_eks_pod_identity_association.atlas_db_migrator.association_arn
}

output "rds_multi_az_enabled" {
  description = "Whether the verified RDS instance was configured for Multi-AZ."
  value       = aws_db_instance.atlas.multi_az
}

output "ingress_controller_role_arn" {
  description = "Pod Identity role for AWS Load Balancer Controller when enabled; empty otherwise."
  value       = try(aws_iam_role.aws_load_balancer_controller[0].arn, "")
}

output "atlas_ui_login_secret_arn" {
  description = "ARN of the generated operator console Basic authentication JSON secret. Not the password."
  value       = aws_secretsmanager_secret.atlas_ui_login.arn
}
