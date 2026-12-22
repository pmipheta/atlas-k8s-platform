# Phase 2 workload identity and network-policy enforcement.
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

# Only the one RDS-managed database credential secret may be read.
resource "aws_iam_role_policy" "atlas_app_secret" {
  name = "atlas-app-read-db-secret"
  role = aws_iam_role.atlas_app_secret.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["secretsmanager:GetSecretValue"]
      Resource = [aws_db_instance.atlas.master_user_secret[0].secret_arn]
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
