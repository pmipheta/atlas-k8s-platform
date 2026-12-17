provider "aws" {
  region  = "ap-southeast-2"
  profile = "atlas-terraform"

  default_tags {
    tags = local.common_tags
  }
}
