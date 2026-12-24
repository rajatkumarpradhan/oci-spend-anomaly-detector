# oci-spend-anomaly-detector

Finds the days when one OCI service breaks away from its own spending habit.

A total that looks normal can hide a service that tripled while another went quiet. This tool scores every service against a baseline built from its own previous days, merges consecutive bad days into one shift, and reports the money involved. It reads a cost file you export from Cost Analysis; it does not call the OCI APIs.

## What it reports

```
$ python -m costanom.cli samples/daily_cost.csv --fail-on high
days 70  services 4  rows 280  total 4445.83
baseline window 21 days, single-day threshold z >= 3.5

SEVERITY CODE     SERVICE         WINDOW                   DAYS    ACTUAL  EXPECTED     DELTA  DELTA%       Z
-------------------------------------------------------------------------------------------------------------
high     COST002  compute         2026-12-19..2026-12-21      3    246.50    136.05    110.45   81.2%   33.40
high     COST001  objectstorage   2026-12-18..2026-12-18      1     61.40      8.88     52.52  591.4%  253.03
low      COST004  loadbalancer    2026-12-01..2026-12-05      5      0.00     16.25    -16.25 -100.0%  -21.92

3 finding(s): 2 high, 0 medium, 1 low
```

Exit codes: `0` nothing at or above `--fail-on`, `2` something is, `1` the file could not be read. That makes it usable as a scheduled check.

## Rules

| Code | Meaning |
| --- | --- |
| COST001 | One day above the baseline by the scaled-deviation threshold, with a jump big enough in money and in percent |
| COST002 | Two or more consecutive such days, reported as one shift with the total delta |
| COST004 | A service that was spending and then reported zero for three days or more |
| COST003 | A service that only starts reporting spend part way through the file, so there is no baseline for it yet |

## How a baseline is built

For each day the tool takes the previous `--window` days (21 by default), uses the **median** as the centre and the **median absolute deviation** scaled by 1.4826 as the spread. Median and MAD ignore the very spikes the tool is looking for, so one bad day does not hide the next one. When the spread is zero the tool falls back to 2% of the median, so a flat series still has a scale.

A day is reported only when all three hold: the score clears `--z` (3.5), the jump is at least `--min-delta` (1.0 in your currency) and at least `--min-pct` (20%) of the baseline. Severity comes from the money, not the score: a flat series gives any jump a huge score, so severity uses the absolute and relative delta instead.

Missing days are kept in the series as zero and listed as missing, so a service that stops reporting shows up instead of silently shortening the window.

## Run it

```
python -m costanom.cli samples/daily_cost.csv              # table
python -m costanom.cli samples/daily_cost.csv --json       # machine readable
python -m costanom.cli samples/daily_cost.csv --window 30 --z 4 --fail-on medium
make check                                                 # tests, both samples, terraform
```

Input is a CSV with `date,service,amount`:

```
date,service,amount
2026-12-18,objectstorage,61.40
```

The file is validated row by row: a bad date, a negative amount, a duplicate service-day or a missing column stops the run with the row number. Nothing is silently dropped.

## Terraform

`terraform/` puts the budget and the alert rules the detector reports against next to the tool:

- `oci_budget_budget` for the compartment, monthly by default
- `oci_budget_alert_rule` per entry in `var.alerts`, three by default (50% actual, 80% actual, 100% forecast)
- outputs for the budget OCID, the alert rule OCIDs by name and the threshold map

```
cd terraform
terraform init -backend=false
terraform validate
terraform test
```

`terraform test` runs eleven cases against a mocked provider: the default plan, a custom alert set, and nine refusals (empty alert list, threshold over the ceiling, unknown alert type, duplicate names, zero budget, unknown reset period, malformed recipient, empty recipient list, compartment that is not an OCID).

## Deployment status

**Not deployed.** No budget, alert rule or any other resource in `terraform/` has been applied to a tenancy. CI plans against a mocked provider only, so no credentials and no OCI account are involved, and nothing in this repository has run against real spend data. The numbers in `samples/` are synthetic.

## Limits

- The input is a file. The tool does not read Cost Analysis, the billing export or Monitoring itself, and it does not know about commitments, credits or refunds, so a month with a large credit can look quieter than it is.
- Currency is whatever the file is in; the tool never converts and never assumes USD.
- Rates and thresholds are per run. There is no seasonality model beyond the trailing window, so a service with a strong weekly shape needs a longer `--window` than a steady one.
- Baseline scoring needs at least seven days of history for a service; a brand new service is not scored.
