# Files read by the UGT page of the project (output/ugt/), written after the daily run:
#   summary.json      one entry per asset: forecasts of the next day (volatility and value at risk
#                     of every model and of their average), model weights, value-at-risk monitor,
#                     posterior of the main parameters, day-of-week effects and their Bayes factor,
#                     weekly decisions; for the project, the sampling experiment of Part 3
#   <ASSET>.json      daily series of the evaluation window for the charts (forecasts, violations
#                     of the value at risk, cumulative log score against HAR, model weights)
#   forecast_log/<date>.csv  the forecasts issued on that date (written once, never overwritten)
# Run: Rscript export_ugt.R      (after 4_evaluation.R and 5_decision.R)
source('functions.R')
p1 <- readRDS('../output/part1_fit.rds'); p3 <- readRDS('../output/part3_sv.rds')
ev <- readRDS('../output/part4_eval.rds'); dec <- read.csv('../output/decisions.csv'); dec$date <- as.Date(dec$date)
out <- '../output/ugt'; dir.create(file.path(out, 'forecast_log'), recursive=TRUE, showWarnings=FALSE)
#######################################################################
# Minimal JSON writer (base R): named lists -> objects, unnamed lists -> arrays, vectors of
# length 1 -> scalars unless wrapped in arr(), data frames -> object of column arrays.
#######################################################################
arr <- function(x) structure(x, json_array=TRUE)
rows <- function(d) lapply(seq_len(nrow(d)), function(i) as.list(d[i, , drop=FALSE]))   # array of objects
json <- function(x, digits=5) {
  if (is.null(x)) return('null')
  if (is.data.frame(x)) x <- lapply(as.list(x), arr)
  if (is.list(x)) {
    v <- vapply(x, json, '', digits=digits)
    if (!is.null(names(x))) return(paste0('{', paste0('"', names(x), '":', v, collapse=','), '}'))
    return(paste0('[', paste(v, collapse=','), ']'))
  }
  a <- isTRUE(attr(x, 'json_array')) || length(x) != 1
  if (inherits(x, 'Date')) x <- format(x)
  v <- if (is.character(x)) ifelse(is.na(x), 'null', paste0('"', gsub('(["\\\\])', '\\\\\\1', x), '"'))
       else if (is.logical(x)) ifelse(is.na(x), 'null', tolower(as.character(x)))
       else ifelse(is.finite(x), formatC(signif(x, digits), digits=digits, format='g', flag='-'), 'null')
  v <- trimws(v)
  if (a) paste0('[', paste(v, collapse=','), ']') else v
}
#######################################################################
# Forecasts of the next day, for every model and for the model average
#######################################################################
mix_stats <- function(f) { nu <- nu_of(f)
  c(sd=sqrt(sum(f$w*f$v*ifelse(is.finite(nu), nu/(nu - 2), 1))), var1=qmix(.01, f), var5=qmix(.05, f)) }
# Status of the coverage test from the non-local prior (Part 2): it confirms a correct rate after a
# few hundred days, where the local prior needs years, and flags a wrong rate almost as fast.
lbf_status <- function(lbf, hit, th0) {                    # Jeffreys: |log BF| > log 10 is strong
  if (lbf > log(10)) { if (hit > th0) 'too_many_breaches' else 'too_few_breaches' }
  else if (lbf < -log(10)) 'coverage_ok' else 'inconclusive'
}
# posterior of nu in HAR-t: mean over the finite values, 2.5% and 97.5% quantiles of the grid
hart_nu <- function(T) {
  p <- exp(T$lp - max(T$lp)); p <- tapply(p/sum(p), T$grid$nu, sum); nu <- as.numeric(names(p))
  q <- function(a) nu[which(cumsum(p) >= a)[1]]
  list(mean=sum(p[is.finite(nu)]*nu[is.finite(nu)])/sum(p[is.finite(nu)]), lo=q(.025), hi=q(.975))
}
summ <- list(); today <- Sys.Date()
for (a in names(ev)) {
  f1 <- p1[[a]]; s3 <- p3[[a]]; e <- ev[[a]]
  F <- list(); nm <- c(S='HAR', S0='HAR-nodum', R250='HAR-roll250', R60='HAR-roll60')
  for (m in names(nm)) F[[nm[m]]] <- mix_logrv(f1$nxt[m, 'm'], f1$nxt[m, 's'], f1$nxt[m, 'df'], f1$c_next)
  F[['HAR-t']] <- f1$T$next_mix
  F[['SV']] <- s3$SV$next_mix; F[['SV-t']] <- s3$SVt$next_mix
  ok <- intersect(colnames(e$W), names(F)); F <- F[ok]     # models with a forecast of the next day
  LS <- sapply(e$scores[ok], function(s) s[, 'logscore'])
  W <- exp(colSums(LS) - max(colSums(LS))); W <- W/sum(W)  # weights after the last day
  F[['BMA']] <- list(w=unlist(lapply(names(W), function(m) W[m]*F[[m]]$w)), v=unlist(lapply(F[names(W)], `[[`, 'v')),
                     nu=unlist(lapply(F[names(W)], nu_of)))
  models <- do.call(rbind, lapply(names(F), function(m) {
    s <- e$scores[[m]]; n <- nrow(s); S1 <- sum(s[, 'hit1']); S5 <- sum(s[, 'hit5'])
    l1 <- lbf_nonlocal(S1, n, .01); l5 <- lbf_nonlocal(S5, n, .05)
    data.frame(model=m, weight=if (m %in% names(W)) W[[m]] else NA, t(mix_stats(F[[m]])),
               logscore=mean(s[, 'logscore']), crps=mean(s[, 'crps']), days=n,
               ls_vs_har=if (n == nrow(e$scores$HAR)) sum(s[, 'logscore'] - e$scores$HAR[, 'logscore']) else NA,
               hit1=S1/n, lbf1_local=lbf_local(S1, n, .01), lbf1_nonlocal=l1, status1=lbf_status(l1, S1/n, .01),
               hit5=S5/n, lbf5_local=lbf_local(S5, n, .05), lbf5_nonlocal=l5, status5=lbf_status(l5, S5/n, .05))
  }))
  # posterior of the main parameters: persistence of the regression, SV-t at the last re-estimation
  n <- length(f1$Z$y); j <- c('lag1', 'week', 'month'); v <- c(0, 1, 1, 1, rep(0, ncol(f1$Z$X) - 4))
  sp <- sqrt(sum(v*(f1$S$P %*% v))*f1$S$d/f1$S$a[n]); pm <- sum(f1$S$b[n, j])
  dr <- s3$SVt$draws; q <- function(z) unname(quantile(z, c(.025, .975)))
  post <- list(persistence=list(mean=pm, lo=pm - qt(.975, f1$S$a[n])*sp, hi=pm + qt(.975, f1$S$a[n])*sp),
               sv_delta=list(mean=mean(dr[, 'delta']), lo=q(dr[, 'delta'])[1], hi=q(dr[, 'delta'])[2]),
               sv_sigv=list(mean=mean(dr[, 'sigv']), lo=q(dr[, 'sigv'])[1], hi=q(dr[, 'sigv'])[2]),
               sv_nu=list(mean=mean(dr[, 'nu']), lo=q(dr[, 'nu'])[1], hi=q(dr[, 'nu'])[2]),
               hart_nu=hart_nu(f1$T),
               sv_estimated_on=format(s3$date[s3$SVt$est - 1]))
  dd <- dec[dec$asset == a, ]; d <- dd[nrow(dd), ]
  # Part 1 at the last day: lag coefficients, day-of-week effects (log RV against Monday) and the
  # log Bayes factor of the model with day dummies against the model without (Part 2)
  dn <- colnames(f1$Z$X)[-(1:4)]
  summ[[length(summ) + 1]] <- list(asset=a, data_through=format(max(e$date)), next_date=format(f1$next_date),
    window_from=format(min(e$date)), last_return=tail(e$r, 1), last_realized_vol=sqrt(tail(f1$Z$rv, 1)),
    models=rows(models), best_model=names(W)[which.max(W)], posterior=post,
    har=as.list(f1$S$b[n, j]), day_effects=as.list(f1$S$b[n, dn]), dummies_lbf=sum(f1$S$lpd) - sum(f1$S0$lpd),
    decisions=list(date=arr(format(dd$date)), p_high=arr(dd$p_high), high=arr(dd$high)),
    decision=list(date=format(d$date), week_from=format(next_days(d$date, 1, f1$w)), p_high=d$p_high,
                  threshold_weekly_rv=d$threshold, forecast_median_weekly_rv=d$forecast_median,
                  action_equal_losses=if (d$p_high > .5) 'reduce' else 'keep', realized_high=d$high))
  # daily series of the window for the charts
  LSd <- sapply(e$scores, function(s) s[, 'logscore'])
  ser <- data.frame(date=e$date, r=e$r, realized_vol=sqrt(p3[[a]]$rv[match(e$date, p3[[a]]$date)]))
  for (m in names(e$scores)) {
    ser[[paste0('sd_', m)]] <- e$scores[[m]][, 'sd']; ser[[paste0('var5_', m)]] <- e$scores[[m]][, 'var5']
    ser[[paste0('var1_', m)]] <- e$scores[[m]][, 'var1']
    ser[[paste0('cumls_', m)]] <- cumsum(LSd[, m] - LSd[, 'HAR'])
    ser[[paste0('hit1_', m)]] <- e$scores[[m]][, 'hit1']; ser[[paste0('hit5_', m)]] <- e$scores[[m]][, 'hit5']
  }
  for (m in colnames(e$W)) ser[[paste0('w_', m)]] <- e$W[, m]
  writeLines(json(list(asset=a, series=ser, decisions=dd[, c('date', 'p_high', 'threshold', 'realized', 'high')]), digits=4),
             file.path(out, paste0(a, '.json')))
  # forecast log: written once per issue date
  lf <- file.path(out, 'forecast_log', paste0(format(max(e$date)), '.csv'))
  row <- data.frame(issued_after=format(max(e$date)), target=format(f1$next_date), asset=a, models[, c('model', 'weight', 'sd', 'var1', 'var5')])
  if (!file.exists(lf)) write.csv(row, lf, row.names=FALSE)
  else if (!(a %in% read.csv(lf)$asset)) write.table(row, lf, sep=',', row.names=FALSE, col.names=FALSE, append=TRUE)
}
# Sampling experiment of Part 3 (3a_jpr_simulation.R): the table of this machine if 3a was run
# here, otherwise the copy kept in ../results (the daily service does not rerun the experiment),
# with the means published by Jacquier, Polson and Rossi for comparison
jf <- c('../output/jpr_sim_table.csv', '../results/jpr_sim_table.csv'); jf <- jf[file.exists(jf)][1]
jpr <- if (!is.na(jf)) list(source=basename(dirname(jf)), rows=read.csv(jf),
                            published=if (file.exists('../results/jpr_published.csv')) read.csv('../results/jpr_published.csv'))
writeLines(json(list(project='bayesian', generated=format(Sys.time(), '%Y-%m-%dT%H:%M:%SZ', tz='UTC'), assets=summ, jpr=jpr)),
           file.path(out, 'summary.json'))
cat('UGT files written for', length(summ), 'assets\n')
