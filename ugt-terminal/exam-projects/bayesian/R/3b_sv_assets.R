# Part 3b. Stochastic volatility on the UGT assets, on daily returns r_t (in %):
#   SV   : the model of Jacquier, Polson and Rossi (1994), Gaussian errors;
#   SV-t : the fat-tailed model of Jacquier, Polson and Rossi (2004), Student t errors.
# (i)  Full-sample posterior of every asset (posterior mean, sd, 95% interval, inefficiency
#      factor) next to the QML estimate; posterior mean of the volatility against the realized one.
# (ii) Out-of-sample forecasts on the common window (see eval_start in functions.R): every B days
#      the parameters are re-estimated by MCMC on all the data before, and the particle filter runs
#      through the next B days, starting from the joint posterior of the parameters and of the last
#      log volatility. Each day gives the one-step predictive density of r_t (a mixture saved for
#      4_evaluation.R) and its log predictive density at the realized return.
# Run: Rscript 3b_sv_assets.R [cores=4] [iterations=10000] [assets=all available, comma separated]
args  <- commandArgs(trailingOnly=TRUE)
cores <- if (length(args) > 0) as.integer(args[1]) else 4
iter  <- if (length(args) > 1) as.integer(args[2]) else 10000
source('functions.R'); source('sv.R'); library(parallel)
todo  <- if (length(args) > 2) strsplit(args[3], ',')[[1]] else available()
dir.create('../output', showWarnings=FALSE); dir.create('../figures', showWarnings=FALSE)
B <- 250                                     # days between two re-estimations
N <- 2000                                    # particles
iter_full <- 3*iter                          # longer chain for the full-sample tables
#######################################################################
# One asset, one model
#######################################################################
run_full <- function(y, fat) {
  f <- sv_mcmc(y, iter_full, iter_full/5, thin=5, fat=fat)
  d <- f$draws[, c('alpha', 'delta', 'sigv', 'nu')]
  list(summary=rbind(mean=colMeans(d), sd=apply(d, 2, sd), q025=apply(d, 2, quantile, .025),
                     q975=apply(d, 2, quantile, .975), IF=apply(d, 2, ineff)),
       hmean=f$hmean, nu=table(d[, 'nu']))
}
run_oos <- function(y, start, fat) sv_extend(list(start=start), y, fat, iter=iter, B=B, N=N)
#######################################################################
# All jobs in parallel: (asset, model, full sample or out of sample)
#######################################################################
# Each job is saved as soon as it ends (output/part3_jobs/), so an interrupted run resumes; the
# folder must be emptied when the data or the settings change.
jobs <- expand.grid(asset=todo, fat=c(FALSE, TRUE), what=c('oos', 'full'), stringsAsFactors=FALSE)
dir.create('../output/part3_jobs', showWarnings=FALSE)
jf <- sprintf('../output/part3_jobs/%s_%s_%s.rds', jobs$asset, ifelse(jobs$fat, 'SVt', 'SV'), jobs$what)
res <- mclapply(seq_len(nrow(jobs)), function(j) {
  if (file.exists(jf[j])) return(readRDS(jf[j]))
  D <- load_daily(jobs$asset[j]); y <- D$r
  set.seed(sum(utf8ToInt(jf[j])))                          # seed tied to the job, not to its position
  r <- if (jobs$what[j] == 'full') run_full(y, jobs$fat[j])
       else run_oos(y, which(D$date >= eval_start(D$date))[1], jobs$fat[j])
  saveRDS(r, jf[j]); r
}, mc.cores=cores, mc.preschedule=FALSE)
err <- sapply(res, inherits, 'try-error')
if (any(err)) stop('failed jobs: ', paste(apply(jobs[err, ], 1, paste, collapse=' '), collapse='; '))
sv <- list()
for (a in todo) {
  D <- load_daily(a); k <- function(fat, what) which(jobs$asset == a & jobs$fat == fat & jobs$what == what)
  sv[[a]] <- list(date=D$date, r=D$r, rv=D$rv, start=which(D$date >= eval_start(D$date))[1],
                  qml=sv_qml(D$r),
                  SV=c(res[[k(FALSE, 'oos')]], full=list(res[[k(FALSE, 'full')]])),
                  SVt=c(res[[k(TRUE, 'oos')]], full=list(res[[k(TRUE, 'full')]])))
}
old <- if (file.exists('../output/part3_sv.rds')) readRDS('../output/part3_sv.rds') else list()
old[names(sv)] <- sv; sv <- old                      # assets run earlier are kept
saveRDS(sv, '../output/part3_sv.rds')
#######################################################################
# Table 6: full-sample posterior, SV and SV-t, with the QML estimate of the SV model
#######################################################################
cat('\nTable 6 - full-sample posterior: mean (sd) [95% interval] {inefficiency factor}; QML\n')
tab6 <- do.call(rbind, lapply(names(sv), function(a) do.call(rbind, lapply(c('SV', 'SVt'), function(m) {
  S <- sv[[a]][[m]]$full$summary; pars <- if (m == 'SV') c('alpha', 'delta', 'sigv') else c('alpha', 'delta', 'sigv', 'nu')
  data.frame(asset=a, n=length(sv[[a]]$r), model=m, par=pars, mean=S['mean', pars], sd=S['sd', pars],
             lo=S['q025', pars], hi=S['q975', pars], IF=S['IF', pars],
             qml=if (m == 'SV') sv[[a]]$qml[pars] else NA)
}))))
print(tab6, digits=3, row.names=FALSE)
write.csv(tab6, '../output/table6_sv_posterior.csv', row.names=FALSE)
#######################################################################
# Table 7: out-of-sample log predictive density of r_t, SV against SV-t
#######################################################################
cat('\nTable 7 - out of sample: mean log predictive density of r_t and log Bayes factor SV-t vs SV\n')
tab7 <- do.call(rbind, lapply(names(sv), function(a) {
  s <- sv[[a]]; t <- s$start:length(s$r)
  data.frame(asset=a, from=s$date[s$start], days=length(t), SV=mean(s$SV$lpd[t]), SVt=mean(s$SVt$lpd[t]),
             logBF_SVt_SV=sum(s$SVt$lpd[t]) - sum(s$SV$lpd[t]))
}))
print(tab7, digits=4, row.names=FALSE)
write.csv(tab7, '../output/table7_sv_oos.csv', row.names=FALSE)
#######################################################################
# Figure: posterior mean of the volatility (full sample) against the realized volatility
#######################################################################
show <- intersect(c('BTC', 'SPX'), names(sv)); if (!length(show)) show <- names(sv)[1]
pdf('../figures/sv_volatility.pdf', width=10, height=3.7*length(show)); par(mfrow=c(length(show), 1), mar=c(3, 4, 2, 1))
for (a in show) {
  s <- sv[[a]]
  plot(s$date, sqrt(s$rv), type='l', col='grey70', log='y', xlab='', ylab='daily volatility (%, log scale)', main=a)
  lines(s$date, sqrt(s$SV$full$hmean), col='blue'); lines(s$date, sqrt(s$SVt$full$hmean), col='red')
  legend('topright', c('realized, sqrt(RV)', 'SV: E(sqrt h | y)', 'SV-t: E(sqrt h | y)'), col=c('grey70', 'blue', 'red'), lty=1, bty='n', cex=.8)
}
invisible(dev.off())
#######################################################################
# Figure: parameters re-estimated along the out-of-sample window
#######################################################################
pdf('../figures/sv_parameters.pdf', width=10, height=3.5*length(names(sv))/1.5)
par(mfrow=c(length(names(sv)), 3), mar=c(3, 4, 2, 1))
for (a in names(sv)) for (j in c('delta', 'sigv', 'nu')) {
  s <- sv[[a]]; P1 <- s$SV$post; P2 <- s$SVt$post; tm <- s$date[P2[, 't']]
  if (j == 'nu') { plot(tm, P2[, j], type='b', col='red', xlab='', ylab='nu', main=paste(a, '- SV-t: nu')); next }
  plot(tm, P1[, j], type='b', col='blue', ylim=range(c(P1[, j], P2[, j])), xlab='', ylab=j, main=paste(a, '-', j))
  lines(tm, P2[, j], type='b', col='red')
}
invisible(dev.off())
cat('\nCorrelation between the log of the posterior mean of h_t and log RV_t:\n')
print(sapply(names(sv), function(a) c(SV=cor(log(sv[[a]]$SV$full$hmean), log(sv[[a]]$rv)),
                                      SVt=cor(log(sv[[a]]$SVt$full$hmean), log(sv[[a]]$rv)))), digits=3)
