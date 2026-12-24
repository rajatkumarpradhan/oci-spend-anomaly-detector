terraform {
  required_version = ">= 1.9.0"
  required_providers {
    oci = {
      source  = "oracle/oci"
      version = ">= 6.0.0"
    }
  }
}

provider "oci" {
  tenancy_ocid = var.tenancy_ocid
  region       = var.region
}

variable "tenancy_ocid" {
  description = "Tenancy OCID. Only needed for a real plan or apply."
  type        = string

  validation {
    condition     = startswith(var.tenancy_ocid, "ocid1.tenancy.")
    error_message = "the tenancy OCID must start with ocid1.tenancy."
  }
}

variable "region" {
  description = "Region identifier, for example ap-mumbai-1."
  type        = string
}

variable "compartment_id" {
  description = "Compartment the budget tracks."
  type        = string

  validation {
    condition     = startswith(var.compartment_id, "ocid1.")
    error_message = "the compartment id must look like an OCID."
  }
}

variable "budget_amount" {
  description = "Monthly budget in the tenancy currency."
  type        = number

  validation {
    condition     = var.budget_amount > 0
    error_message = "a budget must be greater than zero."
  }
}

variable "reset_period" {
  description = "How often the budget resets."
  type        = string
  default     = "MONTHLY"

  validation {
    condition     = contains(["MONTHLY", "YEARLY"], var.reset_period)
    error_message = "the reset period is MONTHLY or YEARLY."
  }
}

variable "alert_recipients" {
  description = "Email addresses that receive the budget alerts."
  type        = list(string)

  validation {
    condition     = length(var.alert_recipients) > 0
    error_message = "at least one alert recipient is required."
  }

  validation {
    condition     = alltrue([for address in var.alert_recipients : can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", address))])
    error_message = "every alert recipient must look like an email address."
  }
}

variable "alerts" {
  description = "Budget alert rules: name, percentage threshold and type."
  type = list(object({
    name      = string
    threshold = number
    type      = string
  }))
  default = [
    { name = "half-spend", threshold = 50, type = "ACTUAL" },
    { name = "most-spent", threshold = 80, type = "ACTUAL" },
    { name = "forecast-over", threshold = 100, type = "FORECAST" },
  ]

  validation {
    condition     = length(var.alerts) > 0 && length(var.alerts) <= 10
    error_message = "give between one and ten alert rules."
  }

  validation {
    condition     = alltrue([for alert in var.alerts : alert.threshold > 0 && alert.threshold <= 1000])
    error_message = "every threshold is a percentage between 1 and 1000."
  }

  validation {
    condition     = alltrue([for alert in var.alerts : contains(["ACTUAL", "FORECAST", "ABSOLUTE"], alert.type)])
    error_message = "an alert type is ACTUAL, FORECAST or ABSOLUTE."
  }

  validation {
    condition     = length(distinct([for alert in var.alerts : alert.name])) == length(var.alerts)
    error_message = "alert names must be unique, they are the for_each keys."
  }
}

# The budget is the line the detector compares the trailing spend against. A
# month that crosses it is worth a finding even when no single day stands out.
resource "oci_budget_budget" "monthly" {
  compartment_id = var.compartment_id
  target_type    = "COMPARTMENT"
  targets        = [var.compartment_id]
  amount         = var.budget_amount
  reset_period   = var.reset_period
  display_name   = "spend-anomaly-detector-budget"
  description    = "Monthly budget the cost anomaly detector measures spend against."

  freeform_tags = {
    managed_by = "spend-anomaly-detector"
  }
}

resource "oci_budget_alert_rule" "this" {
  for_each = { for alert in var.alerts : alert.name => alert }

  budget_id      = oci_budget_budget.monthly.id
  display_name   = each.value.name
  type           = each.value.type
  threshold      = each.value.threshold
  threshold_type = "PERCENTAGE"
  recipients     = join(",", var.alert_recipients)
  message        = "Budget ${each.value.name} crossed ${each.value.threshold}% of the monthly amount."

  freeform_tags = {
    managed_by = "spend-anomaly-detector"
  }
}

output "budget_id" {
  description = "OCID of the budget the detector reports against."
  value       = oci_budget_budget.monthly.id
}

output "alert_rule_ids" {
  description = "Alert rule OCIDs keyed by alert name."
  value       = { for name, rule in oci_budget_alert_rule.this : name => rule.id }
}

output "alert_count" {
  description = "How many alert rules the plan creates."
  value       = length(var.alerts)
}

output "thresholds" {
  description = "Threshold percentage per alert name."
  value       = { for alert in var.alerts : alert.name => alert.threshold }
}
