# Explicit Kubernetes API access for the human operator role.
# The new-Projects assumed role was not automatically bootstrapped as cluster admin.
data "aws_caller_identity" "current" {}

locals {
  eks_admin_principal_arn = "arn:aws:iam::${data.aws_caller_identity.current.account_id}:role/${var.eks_admin_role_name}"
}

resource "aws_eks_access_entry" "admin" {
  cluster_name  = aws_eks_cluster.this.name
  principal_arn = local.eks_admin_principal_arn
  type          = "STANDARD"

  tags = {
    Name = "${local.eks_cluster_name}-operator-access"
  }

  depends_on = [aws_eks_cluster.this]
}

resource "aws_eks_access_policy_association" "admin" {
  cluster_name  = aws_eks_cluster.this.name
  principal_arn = aws_eks_access_entry.admin.principal_arn
  policy_arn    = "arn:aws:eks::aws:cluster-access-policy/AmazonEKSClusterAdminPolicy"

  access_scope {
    type = "cluster"
  }

  depends_on = [aws_eks_access_entry.admin]
}
