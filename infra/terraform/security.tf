# Workload security workload identity and network-policy enforcement.
# Prepared and statically validated locally; not yet applied to AWS.

resource "aws_iam_role" "atlas_app_secret" {
  name = "${var.project_name}-atlas-app-secret-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "pods.eks.amazonaws.com" }
      Action    = ["sts:AssumeRole", "sts:TagSession"]
    }]
  })

  tags = {
    Name = "${local.eks_cluster_name}-atlas-app-secret-role"
  }
}

# The serving runtime may read only the restricted atlas_runtime credential
# and the generated operator-console login secret. It cannot read the
# RDS-managed master credential used by the migration job.
resource "aws_iam_role_policy" "atlas_app_secret" {
  name = "atlas-app-read-runtime-db-secret"
  role = aws_iam_role.atlas_app_secret.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = ["secretsmanager:GetSecretValue"]
      Resource = [
        aws_secretsmanager_secret.atlas_runtime_db.arn,
        aws_secretsmanager_secret.atlas_ui_login.arn,
      ]
    }]
  })
}

resource "aws_eks_pod_identity_association" "atlas_app" {
  cluster_name    = aws_eks_cluster.this.name
  namespace       = var.atlas_app_namespace
  service_account = var.atlas_app_service_account
  role_arn        = aws_iam_role.atlas_app_secret.arn

  tags = {
    Name = "${local.eks_cluster_name}-atlas-api-pod-identity"
  }

  depends_on = [aws_iam_role_policy.atlas_app_secret]
}

# Managed VPC CNI add-on enabling Kubernetes NetworkPolicy enforcement.
resource "aws_eks_addon" "vpc_cni" {
  cluster_name                = aws_eks_cluster.this.name
  addon_name                  = "vpc-cni"
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "OVERWRITE"
  configuration_values = jsonencode({
    enableNetworkPolicy = "true"
  })

  depends_on = [aws_eks_node_group.general]
}

# Pod Identity Agent DaemonSet; application SDK calls obtain short-lived AWS credentials.
resource "aws_eks_addon" "pod_identity_agent" {
  cluster_name                = aws_eks_cluster.this.name
  addon_name                  = "eks-pod-identity-agent"
  resolve_conflicts_on_create = "OVERWRITE"
  resolve_conflicts_on_update = "OVERWRITE"

  depends_on = [aws_eks_node_group.general]
}

# Private Secrets Manager endpoint: keeps AWS SDK secret retrieval off the public internet.
resource "aws_security_group" "secretsmanager_endpoint" {
  name        = "atlas-learning-secretsmanager-endpoint"
  description = "Private Secrets Manager endpoint access from Atlas EKS only"
  vpc_id      = aws_vpc.this.id
  egress      = []

  tags = {
    Name = "atlas-learning-secretsmanager-endpoint"
  }
}

resource "aws_vpc_security_group_ingress_rule" "secretsmanager_from_eks" {
  security_group_id            = aws_security_group.secretsmanager_endpoint.id
  referenced_security_group_id = aws_eks_cluster.this.vpc_config[0].cluster_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 443
  to_port                      = 443
  description                  = "Atlas EKS workloads to Secrets Manager endpoint TLS"
}

resource "aws_vpc_endpoint" "secretsmanager" {
  vpc_id              = aws_vpc.this.id
  service_name        = "com.amazonaws.ap-southeast-2.secretsmanager"
  vpc_endpoint_type   = "Interface"
  subnet_ids          = [aws_subnet.private[0].id, aws_subnet.private[1].id]
  security_group_ids  = [aws_security_group.secretsmanager_endpoint.id]
  private_dns_enabled = true

  tags = {
    Name = "atlas-learning-secretsmanager"
  }

  depends_on = [aws_vpc_security_group_ingress_rule.secretsmanager_from_eks]
}

# High-entropy password for the restricted atlas_runtime database role.
# The generated value is sensitive Terraform state; remote state must be
# encrypted and access-controlled in any persistent deployment.
resource "random_password" "atlas_runtime_db" {
  length           = 48
  special          = false
  override_special = ""
}

resource "aws_secretsmanager_secret" "atlas_runtime_db" {
  name                    = "atlas-learning-postgres-runtime"
  description             = "Restricted Atlas application PostgreSQL runtime credential"
  recovery_window_in_days = 0

  tags = {
    Name = "atlas-learning-postgres-runtime"
  }
}

resource "aws_secretsmanager_secret_version" "atlas_runtime_db" {
  secret_id = aws_secretsmanager_secret.atlas_runtime_db.id
  secret_string = jsonencode({
    username = var.atlas_runtime_db_username
    password = random_password.atlas_runtime_db.result
  })
}

# Separate migration identity: only the short-lived migration Job uses this
# role. It can read the RDS admin credential and the runtime credential so it
# can run migrations, establish the runtime login and reapply grants.
resource "aws_iam_role" "atlas_db_migrator" {
  name = "${var.project_name}-atlas-db-migrator-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "pods.eks.amazonaws.com" }
      Action    = ["sts:AssumeRole", "sts:TagSession"]
    }]
  })

  tags = {
    Name = "${local.eks_cluster_name}-atlas-db-migrator-role"
  }
}

resource "aws_iam_role_policy" "atlas_db_migrator" {
  name = "atlas-db-migrator-secrets"
  role = aws_iam_role.atlas_db_migrator.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = ["secretsmanager:GetSecretValue"]
      Resource = [
        aws_db_instance.atlas.master_user_secret[0].secret_arn,
        aws_secretsmanager_secret.atlas_runtime_db.arn,
      ]
    }]
  })
}

resource "aws_eks_pod_identity_association" "atlas_db_migrator" {
  cluster_name    = aws_eks_cluster.this.name
  namespace       = var.atlas_app_namespace
  service_account = var.atlas_migration_service_account
  role_arn        = aws_iam_role.atlas_db_migrator.arn

  tags = {
    Name = "${local.eks_cluster_name}-atlas-db-migrator-pod-identity"
  }

  depends_on = [
    aws_iam_role_policy.atlas_db_migrator,
    aws_secretsmanager_secret_version.atlas_runtime_db,
  ]
}

# High-entropy HTTP Basic login for the authenticated operator console. This
# is an end-user credential, separate from database/migration/admin roles.
# Generated value lives in encrypted Secrets Manager and local state only.
resource "random_password" "atlas_ui_login" {
  length           = 40
  special          = false
  override_special = ""
}

resource "aws_secretsmanager_secret" "atlas_ui_login" {
  name                    = "atlas-learning-ui-login"
  description             = "Generated operator console login for timed Atlas verification"
  recovery_window_in_days = 0

  tags = {
    Name = "atlas-learning-ui-login"
  }
}

resource "aws_secretsmanager_secret_version" "atlas_ui_login" {
  secret_id = aws_secretsmanager_secret.atlas_ui_login.id
  secret_string = jsonencode({
    username = var.atlas_ui_username
    password = random_password.atlas_ui_login.result
  })
}
