# Storage foundation durable database. Private PostgreSQL, RDS-managed credentials, gp3.
# This file was added for review only; no RDS resource has been applied yet.

locals {
  rds_identifier = "atlas-learning-postgres"
}

resource "aws_db_subnet_group" "atlas" {
  name       = "atlas-learning-rds-private"
  subnet_ids = aws_subnet.private[*].id

  tags = {
    Name = "atlas-learning-rds-private"
  }
}

# Only PostgreSQL from the EKS cluster security group is allowed inbound.
resource "aws_security_group" "rds" {
  name        = "atlas-learning-rds"
  description = "Private PostgreSQL access from Atlas EKS cluster security group only"
  vpc_id      = aws_vpc.this.id

  # RDS PostgreSQL needs no outbound-initiated connections for this workload.
  # Response traffic to allowed PostgreSQL clients is stateful.
  egress = []

  tags = {
    Name = "atlas-learning-rds"
  }
}

resource "aws_vpc_security_group_ingress_rule" "rds_from_eks" {
  security_group_id            = aws_security_group.rds.id
  referenced_security_group_id = aws_eks_cluster.this.vpc_config[0].cluster_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 5432
  to_port                      = 5432
  description                  = "Atlas EKS workloads to PostgreSQL"

  tags = {
    Name = "atlas-learning-rds-from-eks"
  }
}

resource "aws_db_parameter_group" "atlas" {
  name        = "atlas-learning-postgres17"
  family      = "postgres17"
  description = "Require TLS for Atlas PostgreSQL connections"

  parameter {
    name         = "rds.force_ssl"
    value        = "1"
    apply_method = "pending-reboot"
  }

  tags = {
    Name = "atlas-learning-postgres17"
  }
}

resource "aws_db_instance" "atlas" {
  identifier = local.rds_identifier

  engine         = "postgres"
  engine_version = var.rds_engine_version
  instance_class = var.rds_instance_class

  db_name  = var.rds_database_name
  username = var.rds_master_username
  port     = 5432

  # RDS creates and rotates the master password in Secrets Manager.
  # Terraform does not manage or store a plaintext password here.
  manage_master_user_password = true

  allocated_storage      = var.rds_allocated_storage_gib
  storage_type           = "gp3"
  storage_encrypted      = true
  multi_az               = var.rds_multi_az
  publicly_accessible    = false
  db_subnet_group_name   = aws_db_subnet_group.atlas.name
  vpc_security_group_ids = [aws_security_group.rds.id]
  parameter_group_name   = aws_db_parameter_group.atlas.name

  # AWS Free Plan restricts this account to at most 1 day automated retention.
  # Timed learning environment: create a manual snapshot for the restore
  # exercise; final snapshots are skipped so cleanup leaves no billable
  # snapshot. A production policy would use longer retention and final backup.
  backup_retention_period = var.rds_backup_retention_days
  backup_window           = "15:00-15:30"
  maintenance_window      = "sun:16:00-sun:16:30"
  copy_tags_to_snapshot   = true
  skip_final_snapshot     = true
  deletion_protection     = false

  auto_minor_version_upgrade   = false
  apply_immediately            = true
  performance_insights_enabled = false
  monitoring_interval          = 0

  tags = {
    Name = "atlas-learning-postgres"
  }

  depends_on = [aws_vpc_security_group_ingress_rule.rds_from_eks]
}
