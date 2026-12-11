# One Graviton EC2 server runs the API, the worker, Postgres (with pgvector) and Redis with Docker Compose.
# It is reached only through CloudFront (port 80), and administered with Session Manager instead of SSH.
# Postgres, Redis and the model cache live on a separate EBS volume, so replacing the server keeps the data.

data "aws_ssm_parameter" "al2023_arm" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
}

resource "aws_cloudwatch_log_group" "app" {
  name              = "/${var.project}/app"
  retention_in_days = 14
}

resource "aws_instance" "app" {
  ami                    = data.aws_ssm_parameter.al2023_arm.value
  instance_type          = var.instance_type
  subnet_id              = aws_subnet.public.id
  vpc_security_group_ids = [aws_security_group.app.id]
  iam_instance_profile   = aws_iam_instance_profile.app.name

  root_block_device {
    volume_type = "gp3"
    volume_size = 20
    encrypted   = true
  }

  metadata_options {
    http_tokens                 = "required" # IMDSv2 only
    http_put_response_hop_limit = 2          # containers reach the instance role through Docker's bridge
  }

  user_data = templatefile("${path.module}/server/user-data.sh", {
    region         = var.region
    project        = var.project
    log_group      = aws_cloudwatch_log_group.app.name
    backup_bucket  = aws_s3_bucket.backups.id
    data_volume_id = replace(aws_ebs_volume.data.id, "-", "")
    compose_b64    = filebase64("${path.module}/server/compose.yml")
    deploy_b64     = filebase64("${path.module}/server/deploy.sh")
    backup_b64     = filebase64("${path.module}/server/backup.sh")
  })
  user_data_replace_on_change = true

  lifecycle {
    ignore_changes = [ami] # a newer Amazon Linux image should not replace the running server
  }

  tags = { Name = var.project }
}

resource "aws_ebs_volume" "data" {
  availability_zone = aws_subnet.public.availability_zone
  size              = var.data_volume_gb
  type              = "gp3"
  encrypted         = true
  tags              = { Name = "${var.project}-data" }
}

resource "aws_volume_attachment" "data" {
  device_name = "/dev/sdf" # appears as an NVMe device; user-data finds it by volume id
  volume_id   = aws_ebs_volume.data.id
  instance_id = aws_instance.app.id
}

resource "aws_eip" "app" {
  domain   = "vpc"
  instance = aws_instance.app.id
  tags     = { Name = var.project }
}
