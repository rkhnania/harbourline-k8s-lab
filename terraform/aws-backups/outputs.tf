output "bucket" { value = aws_s3_bucket.longhorn.bucket }
output "backup_target_url" {
  description = "What Longhorn's BackupTarget points at."
  value       = "s3://${aws_s3_bucket.longhorn.bucket}@${var.region}/"
}
output "iam_user" { value = aws_iam_user.longhorn.name }
