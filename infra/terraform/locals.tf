locals {
  name_prefix = "${var.project_name}-${var.environment}"

  # The three availability zones observed through the read-only identity check.
  availability_zones = [
    "ap-southeast-2a",
    "ap-southeast-2b",
    "ap-southeast-2c",
  ]

  # Small public ranges are enough for load balancers and a future NAT gateway.
  # Each /24 has 256 addresses. These ranges must not overlap one another.
  public_subnet_cidrs = [
    "10.42.0.0/24",
    "10.42.1.0/24",
    "10.42.2.0/24",
  ]

  # Private ranges are larger /20 networks (4,096 addresses each) for future
  # Kubernetes worker nodes and pods. They are inside the /16 VPC range
  # and do not overlap the public ranges above.
  private_subnet_cidrs = [
    "10.42.16.0/20",
    "10.42.32.0/20",
    "10.42.48.0/20",
  ]

  common_tags = {
    Project     = var.project_name
    Environment = var.environment
    ManagedBy   = "Terraform"
  }
}
