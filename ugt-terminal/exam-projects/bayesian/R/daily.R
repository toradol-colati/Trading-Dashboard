# Daily run of the Bayesian project on the UGT server, after collect.py and build_daily.R.
# 1. Part 1: all regressions refitted on the updated data (seconds; each forecast uses only the
#    data before its day, so a past forecast changes only if those data were revised).
# 2. Part 3: SV and SV-t extended from the state saved the day before (particle filter on the new
#    days, MCMC re-estimation every 250 days); an asset without saved state starts from scratch.
#    Past data can change: a day that a source did not serve is filled in at a later run (and
#    splits the return that covered it and the next day), and new bars can change which ticks are
#    dropped. The saved state is valid only up to the day before the first change, so it is taken
#    back to the re-estimation that precedes that day (to the start of the window if the change
#    comes before it) and extended from there. The state after each block of days is also kept in
#    ../output/part3_progress, so that a run interrupted (the server loses power) resumes there.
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
dir.create('../output/part3_progress', showWarnings=FALSE)
# State o of sv_extend computed on the series (date0, r0), made valid for the series D: unchanged
# if the days it has processed are the same, otherwise taken back (sv_rewind), or NULL (start
# from scratch) if the change comes before the window or moves its start.
sv_sync <- function(o, date0, r0, D, label) {
  if (is.null(o$done) || is.null(date0)) return(o)
  m <- min(length(date0), nrow(D))
  k <- which(date0[1:m] != D$date[1:m] | abs(r0[1:m] - D$r[1:m]) > 1e-8)[1]
  if (is.na(k)) k <- if (nrow(D) < length(date0)) nrow(D) + 1 else Inf
  if (k > o$done) return(o)
  st <- which(D$date >= eval_start(D$date))[1]
  q <- if (k < o$start || st != o$start) NULL else sv_rewind(o, min(k, nrow(D)))
  say(sprintf('%s: data changed from %s, recomputed from %s', label,
              format(if (k <= m) D$date[k] else date0[k]), if (is.null(q)) 'the start of the window' else format(D$date[q$done + 1])))
  q
}
jobs <- expand.grid(asset=available(), model=c('SV', 'SVt'), stringsAsFactors=FALSE)
init <- lapply(seq_len(nrow(jobs)), function(j) {
  a <- jobs$asset[j]; m <- jobs$model[j]; D <- load_daily(a)
  o <- sv_sync(sv[[a]][[m]], sv[[a]]$date, sv[[a]]$r, D, paste(a, m))
  ck <- sprintf('../output/part3_progress/%s_%s.rds', a, m)
  p <- if (file.exists(ck)) tryCatch(readRDS(ck), error=function(e) { say(ck, 'unreadable, not used'); NULL })
  if (!is.null(p)) {                                         # progress of an interrupted run
    q <- sv_sync(p$o, p$date, p$r, D, paste(a, m, '(progress)'))
    if (!is.null(q$done) && (is.null(o$done) || q$done > o$done)) {
      say(sprintf('%s %s: resumed after %s', a, m, format(D$date[q$done]))); o <- q
    }
  }
  if (is.null(o)) o <- list(start=which(D$date >= eval_start(D$date))[1])
  o
})
res <- mclapply(seq_len(nrow(jobs)), function(j) {
  a <- jobs$asset[j]; m <- jobs$model[j]; D <- load_daily(a)
  ck <- sprintf('../output/part3_progress/%s_%s.rds', a, m)
  set.seed(as.integer(D$date[nrow(D)]) + j)                  # a new seed each day, reproducible
  sv_extend(init[[j]], D$r, fat=(m == 'SVt'), save=function(o) {
    saveRDS(list(o=o, date=D$date, r=D$r), paste0(ck, '.tmp')); file.rename(paste0(ck, '.tmp'), ck)
  })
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
