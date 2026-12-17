data "aws_caller_identity" "me" {}

locals {
  # Bucket names are global across every AWS account: the account id makes it ours.
  bucket = "harbourline-longhorn-backups-${data.aws_caller_identity.me.account_id}"
}

resource "aws_s3_bucket" "longhorn" {
  bucket = local.bucket
  # A LAB setting: `terraform destroy` removes the bucket WITH its backups, so
  # tearing the lab down is one command and nothing is left billing. In
  # production this is false - a destroy should never be able to delete backups.
  force_destroy = true
}

# Private, whatever anyone does later: no ACL or policy can make it public.
resource "aws_s3_bucket_public_access_block" "longhorn" {
  bucket                  = aws_s3_bucket.longhorn.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "longhorn" {
  bucket = aws_s3_bucket.longhorn.id
  rule { object_ownership = "BucketOwnerEnforced" }    # ACLs off; the policy decides
}

# Encrypted at rest with S3-managed keys (SSE-S3: free). Trivy's AWS-0132 asks
# for a customer managed KMS key instead - accepted for the lab, not fixed: a
# CMK is ~US$1/month on its own, the whole lab budget. See .trivyignore and
# docs/security-decisions.md. In production: SSE-KMS with a CMK and a bucket key.
resource "aws_s3_bucket_server_side_encryption_configuration" "longhorn" {
  bucket = aws_s3_bucket.longhorn.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "AES256" }
  }
}

# VERSIONING (Trivy AWS-0090, fixed 17 Dec 2026). With versioning on, a delete
# only hides an object behind a "delete marker"; the data stays as an older
# version. Longhorn's key has s3:DeleteObject but NOT s3:DeleteObjectVersion,
# so a stolen key - or a bug - can hide backups but cannot destroy them. That
# is the ransomware case for backups: the copy an attacker can't erase.
resource "aws_s3_bucket_versioning" "longhorn" {
  bucket = aws_s3_bucket.longhorn.id
  versioning_configuration { status = "Enabled" }
}

# NO expiry rule for CURRENT backups, on purpose. Longhorn backups are incremental: a new backup
# stores only changed blocks and points at blocks stored by older ones. If S3
# expired old objects by age, newer backups would point at missing blocks and
# restore nothing - silently. Retention belongs to Longhorn (the RecurringJob's
# `retain`), which deletes a backup only when no newer one needs its blocks.
# What S3 may clean up: uploads that were started and never finished, and
# OLD VERSIONS - copies that Longhorn already deleted or overwrote (it rewrites
# its small metadata files on every backup). They are kept 14 days, the window
# to notice a bad deletion and undo it, then removed so they don't bill forever.
# Expiring a NONcurrent version never touches a block a live backup points at.
resource "aws_s3_bucket_lifecycle_configuration" "longhorn" {
  bucket     = aws_s3_bucket.longhorn.id
  depends_on = [aws_s3_bucket_versioning.longhorn]
  rule {
    id     = "abort-incomplete-uploads"
    status = "Enabled"
    filter {}
    abort_incomplete_multipart_upload { days_after_initiation = 1 }
  }
  rule {
    id     = "expire-old-versions"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration { noncurrent_days = 14 }
    expiration { expired_object_delete_marker = true }
  }
}

# Encrypted in transit too: refuse any request not made over TLS.
resource "aws_s3_bucket_policy" "tls_only" {
  bucket     = aws_s3_bucket.longhorn.id
  depends_on = [aws_s3_bucket_public_access_block.longhorn]
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.longhorn.arn, "${aws_s3_bucket.longhorn.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}

# Longhorn's identity. On EKS a pod would get an IAM role (IRSA) and no key at
# all; a cluster at home cannot assume an AWS role without one, so this is a
# user with ONE thing it can do: read and write this bucket. Nothing else in the
# account. Its access key is made by scripts/seal-longhorn-s3.sh and goes
# straight into a SealedSecret - it never exists in this state file.
resource "aws_iam_user" "longhorn" {
  name = "harbourline-longhorn-backup"
  path = "/harbourline/"
}

resource "aws_iam_user_policy" "longhorn" {
  name = "longhorn-backup-bucket-only"
  user = aws_iam_user.longhorn.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Sid = "ListTheBucket", Effect = "Allow",
        Action   = ["s3:ListBucket", "s3:GetBucketLocation"],
        Resource = aws_s3_bucket.longhorn.arn },
      { Sid = "ReadWriteBackups", Effect = "Allow",
        Action   = ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
        Resource = "${aws_s3_bucket.longhorn.arn}/*" },
    ]
  })
}

# The cost guard: an email if the WHOLE account's month passes US$1 - so it
# also catches anything else left running (an EKS cluster, a load balancer).
resource "aws_budgets_budget" "lab" {
  name         = "harbourline-lab-monthly"
  budget_type  = "COST"
  limit_amount = var.monthly_budget_usd
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.alert_email]
  }
  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.alert_email]
  }
}
