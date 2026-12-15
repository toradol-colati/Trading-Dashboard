# Part 3a. Replication of the sampling experiment of Jacquier, Polson and Rossi (1994)
# Design: E(h) = 0.0009, CV = Var(h)/E(h)^2 in {10, 1, 0.1}, delta in {0.90, 0.95, 0.98}, T = 500.
# For each cell R samples are simulated; on each sample the posterior mean (Gibbs sampler of sv.R)
# and the quasi-maximum likelihood estimate (Harvey, Ruiz and Shephard, 1994) are computed.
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
  if (!is.null(out[[j]]) && nrow(out[[j]]$est) == R) next
  p <- sv_design(.0009, cells$CV[j], cells$delta[j])
  t0 <- Sys.time()
  est <- mclapply(seq_len(R), function(r) {
    set.seed(1000*j + r)
    s <- sv_sim(500, p[1], p[2], p[3])
    f <- sv_mcmc(s$y, n_iter=iter, burn=iter/5)
    q <- tryCatch(sv_qml(s$y, offset=0), error=function(e) rep(NA, 3))
    c(bayes=colMeans(f$draws[, c('alpha','delta','sigv')]), qml=q)
  }, mc.cores=cores)
  out[[j]] <- list(cell=cells[j, ], true=p, est=do.call(rbind, est))
  saveRDS(out, '../output/jpr_sim.rds')                    # saved after every cell
  cat(sprintf('cell %d (CV = %g, delta = %.2f) done in %.1f min\n', j, cells$CV[j], cells$delta[j],
              as.numeric(difftime(Sys.time(), t0, units='mins'))))
}
#######################################################################
# Table: mean and RMSE of the estimates, Bayes posterior mean vs QML
#######################################################################
tab <- do.call(rbind, lapply(out, function(o) {
  E <- o$est; tr <- rep(o$true, 2)
  data.frame(CV=o$cell$CV, delta=o$cell$delta,
             par=rep(c('alpha','delta','sigv'), 2), method=rep(c('Bayes','QML'), each=3),
             true=tr, mean=colMeans(E, na.rm=TRUE), rmse=sqrt(colMeans(sweep(E, 2, tr)^2, na.rm=TRUE)))
}))
print(tab, digits=3, row.names=FALSE)
write.csv(tab, '../output/jpr_sim_table.csv', row.names=FALSE)
