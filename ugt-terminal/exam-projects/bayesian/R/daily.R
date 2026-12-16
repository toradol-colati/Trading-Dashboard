# Daily run of the Bayesian project on the UGT server, after collect.py and build_daily.R.
# 1. Part 1: all regressions refitted on the updated data (seconds; past forecasts do not change,
#    because each of them uses only the data before its day).
# 2. Part 3: SV and SV-t extended from the state saved the day before (particle filter on the new
#    days, MCMC re-estimation every 250 days); an asset without saved state starts from scratch.
# 3. Part 4 (scores, model weights, value-at-risk tests) and Part 5 (weekly decision) rerun.
# 4. export_ugt.R writes the files of the UGT page and the forecast log.
# A failed step stops the run with an error (no partial or invented output).
# Run: Rscript daily.R [cores=2]
args  <- commandArgs(trailingOnly=TRUE)
cores <- if (length(args) > 0) as.integer(args[1]) else 2
source('functions.R'); source('sv.R'); library(parallel)
dir.create('../output', showWarnings=FALSE)
t0 <- Sys.time(); say <- function(...) cat(format(Sys.time(), '%H:%M:%S'), ..., '\n')
#######################################################################
say('Part 1')
fit <- lapply(setNames(nm=available()), fit_part1)
saveRDS(fit, '../output/part1_fit.rds')
#######################################################################
say('Part 3')
sv <- if (file.exists('../output/part3_sv.rds')) readRDS('../output/part3_sv.rds') else list()
jobs <- expand.grid(asset=available(), model=c('SV', 'SVt'), stringsAsFactors=FALSE)
res <- mclapply(seq_len(nrow(jobs)), function(j) {
  a <- jobs$asset[j]; m <- jobs$model[j]; D <- load_daily(a)
  o <- sv[[a]][[m]]
  if (is.null(o)) o <- list(start=which(D$date >= eval_start(D$date))[1])
  set.seed(as.integer(D$date[nrow(D)]) + j)                  # a new seed each day, reproducible
  sv_extend(o, D$r, fat=(m == 'SVt'))
}, mc.cores=cores, mc.preschedule=FALSE)
err <- sapply(res, inherits, 'try-error')
if (any(err)) stop('Part 3 failed for: ', paste(jobs$asset[err], jobs$model[err], collapse=', '), '\n', res[err][[1]])
for (a in available()) {
  D <- load_daily(a); k <- which(jobs$asset == a)
  if (is.null(sv[[a]])) sv[[a]] <- list(qml=sv_qml(D$r))
  sv[[a]][c('date', 'r', 'rv')] <- list(D$date, D$r, D$rv)
  sv[[a]]$start <- res[[k[1]]]$start
  sv[[a]]$SV <- res[[k[jobs$model[k] == 'SV']]]; sv[[a]]$SVt <- res[[k[jobs$model[k] == 'SVt']]]
}
saveRDS(sv, '../output/part3_sv.rds')
#######################################################################
for (s in c('4_evaluation.R', '5_decision.R', 'export_ugt.R')) {
  say(s)
  st <- system2('Rscript', s, stdout='', stderr='')
  if (st != 0) stop(s, ' failed (exit status ', st, ')')
}
say('done in', round(as.numeric(difftime(Sys.time(), t0, units='mins')), 1), 'min')
