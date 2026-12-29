#!/usr/bin/env Rscript
# Independent R survival::survfit() cross-check for BASICs Kaplan-Meier
# complementary log-log (cloglog) Greenwood 95% CIs.
#
# Uses only base R and the `survival` package (no jsonlite required).
# Run from the repository root:
#   Rscript analysis/crosscheck_r_survival.R
#
# Outputs structured pipe-delimited records covering:
#   1. All 8 synthetic boundary/unit-test cases
#   2. All 12 benchmark survival curves in app/benchmark_results.csv
#      (3 scenarios x 2 routing modes x {t95_ticks, t100_ticks})
#   3. Pointwise (time, surv, lower, upper) values for every event time
#   4. Full R sessionInfo() and package version metadata

suppressPackageStartupMessages(library(survival))

fmt <- function(x) {
  if (length(x) == 0 || is.na(x) || is.nan(x)) "NA" else format(as.numeric(x), digits = 15, scientific = FALSE)
}

resolve_benchmark_csv <- function() {
  candidates <- c("app/benchmark_results.csv", "../app/benchmark_results.csv")
  for (p in candidates) {
    if (file.exists(p)) return(p)
  }
  stop("Could not locate app/benchmark_results.csv. Run from repository root or analysis/.")
}

emit_case <- function(name, times, events, include_pointwise = TRUE) {
  fit <- survfit(Surv(times, events) ~ 1, conf.type = "log-log")
  sm <- summary(fit)
  tb <- sm$table
  cat(sprintf(
    "SUMMARY|%s|%d|%d|%s|%s|%s\n",
    name,
    length(times),
    sum(events),
    fmt(tb["median"]),
    fmt(tb["0.95LCL"]),
    fmt(tb["0.95UCL"])
  ))
  if (include_pointwise && length(sm$time) > 0) {
    for (i in seq_along(sm$time)) {
      cat(sprintf(
        "POINT|%s|%s|%s|%s|%s\n",
        name,
        fmt(sm$time[i]),
        fmt(sm$surv[i]),
        fmt(sm$lower[i]),
        fmt(sm$upper[i])
      ))
    }
  }
}

cat(sprintf(
  "META|r_version=%s|survival_version=%s\n",
  R.version.string,
  as.character(packageVersion("survival"))
))

# 1. Eight synthetic boundary cases matching analysis/test_statistics.py
emit_case("below_50pct", c(50, 60, 280, 280, 280), c(1, 1, 0, 0, 0))
emit_case("heavily_censored_past_median", c(10, 20, 30, 40, 50, 280, 280, 280, 280), c(1, 1, 1, 1, 1, 0, 0, 0, 0))
emit_case("all_events_ties", c(10, 10, 20, 30, 40, 50), c(1, 1, 1, 1, 1, 1))
emit_case("single_tie_zero_gw", c(10, 10, 10), c(1, 1, 1))
emit_case("all_events_12", seq(10, 120, by = 10), rep(1, 12))
emit_case("tied_events_and_censoring", c(10, 10, 20, 20, 30, 40), c(1, 0, 1, 0, 1, 1))
emit_case("all_censored", c(10, 20, 30), c(0, 0, 0))
emit_case("exact_half_4", c(10, 20, 30, 40), c(1, 1, 1, 1))

# 2. All 12 benchmark survival curves (3 scenarios x 2 modes x {T95, T100})
bench_path <- resolve_benchmark_csv()
df <- read.csv(bench_path, stringsAsFactors = FALSE)
scenarios <- c("kv_school_campus", "odisha_flood_ward", "crowd_hall")
modes <- c("static", "dynamic")

for (sc in scenarios) {
  for (md in modes) {
    sub <- df[df$scenario_id == sc & df$mode == md, ]
    if (nrow(sub) != 100) {
      stop(sprintf("Expected 100 rows for %s/%s, found %d", sc, md, nrow(sub)))
    }
    r95 <- ifelse(tolower(as.character(sub$reached_95)) == "true", 1L, 0L)
    r100 <- ifelse(tolower(as.character(sub$reached_100)) == "true", 1L, 0L)
    emit_case(sprintf("%s__%s__t95_ticks", sc, md), as.numeric(sub$t95_ticks), r95)
    emit_case(sprintf("%s__%s__t100_ticks", sc, md), as.numeric(sub$t100_ticks), r100)
  }
}

cat("SESSION_INFO_BEGIN\n")
print(sessionInfo())
cat("SESSION_INFO_END\n")
