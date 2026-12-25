# Opt-in AWS Load Balancer Controller identity for authenticated HTTPS ingress.
# Policy vendored from kubernetes-sigs/aws-load-balancer-controller v3.8.0
# docs/install/iam_policy.json (SHA-256 pinned in docs/ingress.md).
variable "enable_ingress_controller" {
  description = "Create least-privilege Pod Identity for the AWS Load Balancer Controller during ingress verification."
  type        = bool
  default     = false
}

resource "aws_iam_policy" "aws_load_balancer_controller" {
  count       = var.enable_ingress_controller ? 1 : 0
  name        = "${var.project_name}-aws-lbc-policy"
  description = "Least-privilege AWS Load Balancer Controller policy vendored from v3.8.0"
  policy      = file("${path.module}/iam/aws-load-balancer-controller-v3.8.0.json")

  tags = {
    Name = "${local.eks_cluster_name}-aws-lbc-policy"
  }
}

resource "aws_iam_role" "aws_load_balancer_controller" {
  count = var.enable_ingress_controller ? 1 : 0
  name  = "${var.project_name}-aws-lbc-role"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "pods.eks.amazonaws.com" }
      Action    = ["sts:AssumeRole", "sts:TagSession"]
    }]
  })

  tags = {
    Name = "${local.eks_cluster_name}-aws-lbc-role"
  }
}

resource "aws_iam_role_policy_attachment" "aws_load_balancer_controller" {
  count      = var.enable_ingress_controller ? 1 : 0
  role       = aws_iam_role.aws_load_balancer_controller[0].name
  policy_arn = aws_iam_policy.aws_load_balancer_controller[0].arn
}

resource "aws_eks_pod_identity_association" "aws_load_balancer_controller" {
  count           = var.enable_ingress_controller ? 1 : 0
  cluster_name    = aws_eks_cluster.this.name
  namespace       = "kube-system"
  service_account = "aws-load-balancer-controller"
  role_arn        = aws_iam_role.aws_load_balancer_controller[0].arn

  tags = {
    Name = "${local.eks_cluster_name}-aws-lbc-pod-identity"
  }

  depends_on = [aws_iam_role_policy_attachment.aws_load_balancer_controller]
}
