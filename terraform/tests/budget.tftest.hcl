# The provider is mocked, so the plan runs without credentials or a tenancy.
mock_provider "oci" {}

variables {
  tenancy_ocid     = "ocid1.tenancy.oc1..aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  region           = "ap-mumbai-1"
  compartment_id   = "ocid1.compartment.oc1..aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
  budget_amount    = 250
  alert_recipients = ["platform@example.com"]
}

run "plans_a_budget_and_three_alerts" {
  command = plan

  assert {
    condition     = output.alert_count == 3
    error_message = "the default alert set has three rules."
  }

  assert {
    condition     = output.thresholds["half-spend"] == 50
    error_message = "the first default alert sits at 50 percent."
  }

  assert {
    condition     = oci_budget_budget.monthly.reset_period == "MONTHLY"
    error_message = "the default reset period is monthly."
  }
}

run "accepts_a_custom_alert_set" {
  command = plan

  variables {
    alerts = [
      { name = "quarter", threshold = 25, type = "ACTUAL" },
      { name = "absolute", threshold = 120, type = "ABSOLUTE" },
    ]
  }

  assert {
    condition     = output.alert_count == 2
    error_message = "the plan follows the alert list it is given."
  }

  assert {
    condition     = output.thresholds["absolute"] == 120
    error_message = "the threshold is carried through to the output."
  }
}

run "rejects_an_empty_alert_list" {
  command = plan

  variables {
    alerts = []
  }

  expect_failures = [var.alerts]
}

run "rejects_a_threshold_over_the_ceiling" {
  command = plan

  variables {
    alerts = [{ name = "silly", threshold = 5000, type = "ACTUAL" }]
  }

  expect_failures = [var.alerts]
}

run "rejects_an_unknown_alert_type" {
  command = plan

  variables {
    alerts = [{ name = "odd", threshold = 50, type = "GUESS" }]
  }

  expect_failures = [var.alerts]
}

run "rejects_duplicate_alert_names" {
  command = plan

  variables {
    alerts = [
      { name = "same", threshold = 50, type = "ACTUAL" },
      { name = "same", threshold = 80, type = "ACTUAL" },
    ]
  }

  expect_failures = [var.alerts]
}

run "rejects_a_zero_budget" {
  command = plan

  variables {
    budget_amount = 0
  }

  expect_failures = [var.budget_amount]
}

run "rejects_an_unknown_reset_period" {
  command = plan

  variables {
    reset_period = "WEEKLY"
  }

  expect_failures = [var.reset_period]
}

run "rejects_a_bad_recipient" {
  command = plan

  variables {
    alert_recipients = ["not-an-address"]
  }

  expect_failures = [var.alert_recipients]
}

run "rejects_an_empty_recipient_list" {
  command = plan

  variables {
    alert_recipients = []
  }

  expect_failures = [var.alert_recipients]
}

run "rejects_a_compartment_that_is_not_an_ocid" {
  command = plan

  variables {
    compartment_id = "my-compartment"
  }

  expect_failures = [var.compartment_id]
}
