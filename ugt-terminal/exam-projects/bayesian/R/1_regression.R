# Part 1. Conjugate Bayesian regression for the log realized variance y_t = log RV_t
#   y_t = x_t' beta + e_t,  e_t ~ N(0, sigma2),  beta | sigma2 ~ N(b0, sigma2 B0),  sigma2 ~ IG(a0/2, d0/2)
# x_t = (1, y_{t-1}, mean of y over the previous w days, over the previous 4w days, day dummies).
# Sequential (expanding) estimation, rolling windows, comparison with OLS, prior sensitivity.
# Run: Rscript 1_regression.R            (data in ../../data/daily, see ../../data/build_daily.R)
source('functions.R')
dir.create('../figures', showWarnings=FALSE); dir.create('../output', showWarnings=FALSE)
show <- c('BTC', 'SPX')                       # assets shown in the figures (one crypto, one index)
show <- intersect(show, available()); if (!length(show)) show <- available()[1]
fit <- list(); chk <- NULL
#######################################################################
# Estimation for every asset; check: the sum of the one-step log predictive densities equals the
# closed-form log marginal likelihood
#######################################################################
for (a in available()) {
  fit[[a]] <- f <- fit_part1(a)                          # see functions.R
  chk <- rbind(chk, data.frame(asset=a, n=length(f$Z$y), sum_lpd=sum(f$S$lpd), logml=nig_logml(f$Z$y, f$Z$X, f$pr)))
  cat(sprintf('%-6s n = %4d | sum of log predictive densities %.3f = log m(y) %.3f\n',
              a, chk$n[nrow(chk)], chk$sum_lpd[nrow(chk)], chk$logml[nrow(chk)]))
}
saveRDS(fit, '../output/part1_fit.rds')
write.csv(chk, '../output/logml_check.csv', row.names=FALSE)
#######################################################################
# Table 1: posterior at the end of the sample vs OLS
#######################################################################
cat('\nTable 1 - end of sample: posterior mean [95% credible interval] and OLS [95% confidence interval]\n')
tab1 <- do.call(rbind, lapply(names(fit), function(a) {
  f <- fit[[a]]; n <- length(f$Z$y); df <- f$S$a[n]
  j <- c('lag1', 'week', 'month')
  b <- f$S$b[n, j]; sb <- f$S$sdb[n, j]; bo <- f$O$b[n, j]; so <- f$O$se[n, j]
  # persistence = lag1 + week + month, with its posterior scale from the full posterior matrix
  v <- c(0, 1, 1, 1, rep(0, ncol(f$Z$X) - 4))
  sp <- sqrt(sum(v*(f$S$P %*% v))*f$S$d/df)
  data.frame(asset=a, n=n, coef=c(j, 'persistence'), bayes=c(b, sum(b)),
             lo=c(b - qt(.975, df)*sb, sum(b) - qt(.975, df)*sp), hi=c(b + qt(.975, df)*sb, sum(b) + qt(.975, df)*sp),
             ols=c(bo, sum(bo)), olo=c(bo - qt(.975, n - ncol(f$Z$X))*so, NA), ohi=c(bo + qt(.975, n - ncol(f$Z$X))*so, NA))
}))
print(tab1, digits=3, row.names=FALSE)
write.csv(tab1, '../output/table1_posterior.csv', row.names=FALSE)
#######################################################################
# Table 2: one-step forecasts of y, mean log predictive density on a common window
# (the last 4w + 250 + 1 days are needed by the regressors and by the 250-day window)
#######################################################################
cat('\nTable 2 - mean log predictive density of y_t (higher is better)\n')
tab2 <- do.call(rbind, lapply(names(fit), function(a) {
  f <- fit[[a]]; n <- length(f$Z$y); t <- 251:n
  data.frame(asset=a, days=length(t), from=f$Z$date[251], sequential=mean(f$S$lpd[t]),
             no_dummies=mean(f$S0$lpd[t]), rolling250=mean(f$R250$lpd[t]), rolling60=mean(f$R60$lpd[t]),
             logBF_dummies=sum(f$S$lpd) - sum(f$S0$lpd))
}))
print(tab2, digits=4, row.names=FALSE)
write.csv(tab2, '../output/table2_lpd.csv', row.names=FALSE)
#######################################################################
# Figure 1: data
#######################################################################
pdf('../figures/data.pdf', width=10, height=7.5); par(mfrow=c(3, 3), mar=c(3, 4, 2, 1))
for (a in names(fit)) {
  Z <- fit[[a]]$Z
  plot(Z$date, Z$y, type='l', col='grey50', xlab='', ylab='log RV', main=a)
  lines(Z$date, stats::filter(Z$y, rep(1/30, 30), sides=1), col='blue')
}
invisible(dev.off())
#######################################################################
# Figure 2: sequential estimates, posterior mean vs OLS, small and large sample
#######################################################################
for (a in show) {
  f <- fit[[a]]; Z <- f$Z; n <- length(Z$y); time <- Z$date
  pdf(sprintf('../figures/sequential_%s.pdf', a), width=10, height=9); par(mfrow=c(3, 2), mar=c(4, 4, 3, 1))
  for (j in c('lag1', 'week', 'month')) for (s in 1:2) {
    k <- if (s == 1) 31:90 else 250:n
    b <- f$S$b[k, j]; lo <- b - qt(.975, f$S$a[k])*f$S$sdb[k, j]; hi <- b + qt(.975, f$S$a[k])*f$S$sdb[k, j]
    bo <- f$O$b[k, j]; tq <- qt(.975, k - ncol(Z$X)); olo <- bo - tq*f$O$se[k, j]; ohi <- bo + tq*f$O$se[k, j]
    plot(time[k], b, type='n', ylim=range(c(lo, hi, olo, ohi), na.rm=TRUE), xlab='', ylab=paste('beta', j),
         main=sprintf('%s, %s: %s', a, j, if (s == 1) 'first observations' else 'from n = 250'))
    polygon(c(time[k], rev(time[k])), c(lo, rev(hi)), col=adjustcolor('blue', .15), border=NA)
    lines(time[k], b, col='blue'); lines(time[k], bo, col='red')
    lines(time[k], olo, col='red', lty=2); lines(time[k], ohi, col='red', lty=2)
    abline(h=f$pr$b0[match(j, colnames(Z$X))], lty=3)
    if (j == 'lag1' && s == 1) legend('topright', c('Bayes mean', 'OLS', '95% credible interval', '95% confidence interval', 'prior mean'),
           col=c('blue', 'red', adjustcolor('blue', .3), 'red', 'black'), lty=c(1, 1, 1, 2, 3), lwd=c(1, 1, 6, 1, 1), cex=.7, bty='n')
  }
  invisible(dev.off())
}
#######################################################################
# Figure 3: weight of the data in the posterior mean. b_n = W_n b_OLS + (I - W_n) b0 with
# W_n = (B0^{-1} + X'X)^{-1} X'X; plotted: 1 - diagonal of W_n (the weight left to the prior).
#######################################################################
pdf('../figures/weights.pdf', width=10, height=3.7); par(mfrow=c(1, length(show)), mar=c(4, 4, 3, 1))
for (a in show) {
  f <- fit[[a]]; X <- f$Z$X; iB0 <- solve(f$pr$B0); nn <- seq(15, nrow(X), by=5)
  Wd <- t(sapply(nn, function(t) { XX <- crossprod(X[1:t, , drop=FALSE]); diag(solve(iB0 + XX, XX)) }))
  matplot(nn, 1 - Wd[, 2:4], type='l', log='xy', lty=1:3, col=1:3, xlab='Number of observations, n',
          ylab='1 - w_n (log scale)', main=a)
  legend('bottomleft', c('lag1', 'week', 'month'), lty=1:3, col=1:3, bty='n', cex=.8)
}
invisible(dev.off())
#######################################################################
# Figure 4: persistence lag1 + week + month: sequential vs rolling windows
#######################################################################
pdf('../figures/rolling.pdf', width=10, height=3.7*ceiling(length(fit)/3)/1.5)
par(mfrow=c(ceiling(length(fit)/3), 3), mar=c(3, 4, 2, 1))
for (a in names(fit)) {
  f <- fit[[a]]; tm <- f$Z$date; j <- c('lag1', 'week', 'month')
  ps <- rowSums(f$S$b[, j]); p250 <- rowSums(f$R250$b[, j]); p60 <- rowSums(f$R60$b[, j])
  k <- 251:length(tm)
  plot(tm[k], p60[k], type='l', col=adjustcolor('darkgreen', .5), ylim=c(-.5, 1.5), xlab='', ylab='persistence', main=a)
  lines(tm[k], p250[k], col='darkgreen', lwd=1.5); lines(tm[k], ps[k], col='blue', lwd=1.5); abline(h=1, lty=3)
  if (a == names(fit)[1]) legend('bottomleft', c('sequential', 'rolling 250', 'rolling 60'),
                                 col=c('blue', 'darkgreen', adjustcolor('darkgreen', .5)), lty=1, cex=.7, bty='n')
}
invisible(dev.off())
#######################################################################
# Sensitivity to the prior: prior mean of the persistence (1/3, 1/3, 1/3 or 0), scale g of B0,
# weight a0 of the prior on sigma2. Effect on the first observations and on the 60-day window.
#######################################################################
grid <- expand.grid(persist=c(TRUE, FALSE), g=c(.01, .1, 1, 10, 100), a0=c(1, 5, 50))
cat('\nTable 3 - prior sensitivity: lag1 coefficient after 30 observations, and mean log predictive\n')
cat('density of the 60-day rolling forecasts (all days from n = 61)\n')
tab3 <- do.call(rbind, lapply(show, function(a) {
  f <- fit[[a]]; Z <- f$Z; k <- ncol(Z$X); n <- length(Z$y)
  do.call(rbind, lapply(seq_len(nrow(grid)), function(i) {
    pr <- prior_bench(k, g=grid$g[i], persist=grid$persist[i], a0=grid$a0[i])
    S <- nig_seq(Z$y[1:30], Z$X[1:30, ], pr); R <- nig_roll(Z$y, Z$X, pr, 60)
    data.frame(asset=a, persist=grid$persist[i], g=grid$g[i], a0=grid$a0[i],
               lag1_n30=S$b[30, 'lag1'], persistence_n30=sum(S$b[30, c('lag1', 'week', 'month')]),
               lpd_roll60=mean(R$lpd[61:n]))
  }))
}))
print(tab3, digits=3, row.names=FALSE)
write.csv(tab3, '../output/table3_sensitivity.csv', row.names=FALSE)
pdf('../figures/sensitivity.pdf', width=10, height=3.7*length(show)); par(mfrow=c(length(show), 2), mar=c(4, 4, 3, 1))
for (a in show) {
  f <- fit[[a]]; Z <- f$Z; k <- ncol(Z$X); kk <- 1:60
  for (persist in c(TRUE, FALSE)) {
    B <- sapply(c(.01, .1, 1, 10, 100), function(g) rowSums(nig_seq(Z$y[kk], Z$X[kk, ], prior_bench(k, g=g, persist=persist))$b[, 2:4]))
    plot(kk, rowSums(f$O$b[kk, 2:4]), type='l', lwd=2, col='grey', ylim=c(-1, 2), xlab='Number of observations, n',
         ylab='persistence', main=sprintf('%s: prior mean of persistence %s', a, if (persist) '1' else '0'))
    for (i in 1:5) lines(kk, B[, i], col=i, lty=i)
    legend('topright', c('OLS', paste('g =', c(.01, .1, 1, 10, 100))), col=c('grey', 1:5), lty=c(1, 1:5), lwd=c(2, rep(1, 5)), cex=.7, bty='n')
  }
}
invisible(dev.off())
