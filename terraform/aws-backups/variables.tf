variable "region" {
  description = "Same region as the EKS work: Sydney."
  type        = string
  default     = "ap-southeast-2"
}

variable "alert_email" {
  description = "Where the budget alert goes. Pass as TF_VAR_alert_email; never committed."
  type        = string
}

variable "monthly_budget_usd" {
  description = "Alert when the whole account's month passes this. The lab should cost cents."
  type        = string
  default     = "1"
}
