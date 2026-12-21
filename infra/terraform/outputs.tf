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
