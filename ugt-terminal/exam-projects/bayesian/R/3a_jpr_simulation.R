# Part 3a. Replication of the sampling experiment of Jacquier, Polson and Rossi (1994)
# Design: E(h) = 0.0009, CV = Var(h)/E(h)^2 in {10, 1, 0.1}, delta in {0.90, 0.95, 0.98}, T = 500.
# For each cell R samples are simulated; on each sample the posterior mean and the 95% credible
# interval (Gibbs sampler of sv.R) and the quasi-maximum likelihood estimate (Harvey, Ruiz and
# Shephard, 1994) are computed.
# Run: Rscript 3a_jpr_simulation.R [R=200] [cores=3] [iterations=10000]
args <- commandArgs(trailingOnly=TRUE)
R     <- if (length(args) > 0) as.integer(args[1]) else 200
cores <- if (length(args) > 1) as.integer(args[2]) else 3
iter  <- if (length(args) > 2) as.integer(args[3]) else 10000
source('sv.R'); library(parallel)
dir.create('../output', showWarnings=FALSE)
#######################################################################
cells <- expand.grid(delta=c(.90, .95, .98), CV=c(10, 1, .1))
out <- vector('list', nrow(cells))
if (file.exists('../output/jpr_sim.rds')) {                 # resume: cells already done are kept
  old <- readRDS('../output/jpr_sim.rds'); out[seq_along(old)] <- old
}
for (j in seq_len(nrow(cells))) {
  if (!is.null(out[[j]]) && nrow(out[[j]]$est) == R && 'lo.delta' %in% colnames(out[[j]]$est)) next
  p <- sv_design(.0009, cells$CV[j], cells$delta[j])
  t0 <- Sys.time()
  est <- mclapply(seq_len(R), function(r) {
    set.seed(1000*j + r)
    s <- sv_sim(500, p[1], p[2], p[3])
    f <- sv_mcmc(s$y, n_iter=iter, burn=iter/5); D <- f$draws[, c('alpha','delta','sigv')]
    q <- tryCatch(sv_qml(s$y, offset=0), error=function(e) rep(NA, 3))
    c(bayes=colMeans(D), qml=q, lo=apply(D, 2, quantile, .025), hi=apply(D, 2, quantile, .975))
  }, mc.cores=cores)
  out[[j]] <- list(cell=cells[j, ], true=p, est=do.call(rbind, est))
  saveRDS(out, '../output/jpr_sim.rds')                    # saved after every cell
  cat(sprintf('cell %d (CV = %g, delta = %.2f) done in %.1f min\n', j, cells$CV[j], cells$delta[j],
              as.numeric(difftime(Sys.time(), t0, units='mins'))))
}
#######################################################################
# Table: mean, root mean squared error and median absolute error of the estimates, Bayes posterior
# mean vs QML; for the posterior, also the share of samples whose 95% credible interval contains
# the true value and the mean width of the interval. When the variance of the volatility is small
# (CV = 0.1, and a few samples with CV = 1) the data say little about delta: its posterior spreads
# over most of (-1, 1) and the posterior mean falls far from the truth, which inflates the RMSE;
# the median absolute error is not affected by a few such samples, and the width of the interval
# shows how much is known. 3c_jpr_checks.R shows that this is the posterior, not the sampler.
#######################################################################
tab <- do.call(rbind, lapply(out, function(o) {
  E <- o$est[, 1:6]; tr <- rep(o$true, 2); A <- abs(sweep(E, 2, tr))
  lo <- o$est[, 7:9]; hi <- o$est[, 10:12]
  data.frame(CV=o$cell$CV, delta=o$cell$delta,
             par=rep(c('alpha','delta','sigv'), 2), method=rep(c('Bayes','QML'), each=3),
             true=tr, mean=colMeans(E, na.rm=TRUE), rmse=sqrt(colMeans(A^2, na.rm=TRUE)),
             mae=apply(A, 2, median, na.rm=TRUE),
             cover=c(colMeans(sweep(lo, 2, o$true) <= 0 & sweep(hi, 2, o$true) >= 0), rep(NA, 3)),
             width=c(colMeans(hi - lo), rep(NA, 3)))
}))
print(tab, digits=3, row.names=FALSE)
write.csv(tab, '../output/jpr_sim_table.csv', row.names=FALSE)
