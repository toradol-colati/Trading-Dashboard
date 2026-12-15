# Part 2. Bayes factors
# (a) Day-of-week effect in the regression of Part 1: M1 (with day dummies) against M0 (without).
#     Proper conjugate priors: log BF = log m1(y) - log m0(y) = difference of the sums of the
#     one-step log predictive densities; its dependence on the prior variance of the dummy
#     coefficients (Lindley's paradox); the fractional Bayes factor with the reference prior.
# (b) Violation rate of a 5% value at risk: local and non-local priors, rate at which the Bayes
#     factor accumulates evidence for a true null (simulation, as in NonlocalPrior.pdf p. 31).
# Run: Rscript 2_tests.R          (after 1_regression.R)
source('functions.R')
fit <- readRDS('../output/part1_fit.rds')
#######################################################################
# (a) Day-of-week effect
#######################################################################
gd <- c(.001, .01, .1, 1, 10, 100, 1e4)                    # prior variance scale of the dummies
cat('Table 4 - day-of-week effect: log BF_10 (M1 with dummies against M0 without)\n')
tab4 <- do.call(rbind, lapply(names(fit), function(a) {
  f <- fit[[a]]; y <- f$Z$y; X1 <- f$Z$X; X0 <- X1[, 1:4]; n <- length(y); k1 <- ncol(X1)
  lbf <- sapply(gd, function(g) {
    p1 <- prior_bench(k1); diag(p1$B0)[-(1:4)] <- .25*g
    nig_logml(y, X1, p1) - nig_logml(y, X0, prior_bench(4))
  })
  names(lbf) <- paste0('g=', gd)
  data.frame(asset=a, n=n, t(lbf), FBF_min=log_fbf(y, X1, X0, (k1 + 1)/n), FBF_sqrt=log_fbf(y, X1, X0, 1/sqrt(n)),
             check.names=FALSE)
}))
print(tab4, digits=4, row.names=FALSE)
write.csv(tab4, '../output/table4_dummies.csv', row.names=FALSE)
# path of the log BF as the sample grows (benchmark prior, and fractional with b = (k1+1)/n)
pdf('../figures/bf_dummies.pdf', width=10, height=3.7); par(mfrow=c(1, 2), mar=c(4, 4, 3, 1))
for (a in intersect(c('BTC', 'SPX'), names(fit))) {
  f <- fit[[a]]; y <- f$Z$y; X1 <- f$Z$X; X0 <- X1[, 1:4]; k1 <- ncol(X1)
  nn <- seq(3*k1, length(y), by=5)
  lbf <- cumsum(f$S$lpd - f$S0$lpd)[nn]
  lf <- sapply(nn, function(t) log_fbf(y[1:t], X1[1:t, ], X0[1:t, ], (k1 + 1)/t))
  plot(f$Z$date[nn], lbf, type='l', col='blue', ylim=range(c(lbf, lf, 0)), xlab='', ylab='log BF_10', main=a)
  lines(f$Z$date[nn], lf, col='red', lty=2); abline(h=0, lty=3)
  legend('topleft', c('proper prior (benchmark)', 'fractional, b = (k+1)/n'), col=c('blue', 'red'), lty=1:2, bty='n', cex=.8)
}
invisible(dev.off())
#######################################################################
# (b) Value-at-risk violations: S ~ Bin(n, theta), H0: theta = 0.05
#######################################################################
set.seed(42); th0 <- .05; N <- 2000; R <- 1000
sim <- function(theta) {
  L <- matrix(0, N, R); NL <- matrix(0, N, R)
  for (r in 1:R) { S <- cumsum(rbinom(N, 1, theta)); L[, r] <- lbf_local(S, 1:N, th0); NL[, r] <- lbf_nonlocal(S, 1:N, th0) }
  list(L=L, NL=NL)
}
H0 <- sim(.05); H1 <- sim(.08)
pdf('../figures/bf_var_sim.pdf', width=10, height=3.7); par(mfrow=c(1, 2), mar=c(4, 4, 3, 1))
for (s in 1:2) {
  M <- if (s == 1) H0 else H1; nn <- 1:N
  qL <- apply(M$L, 1, quantile, c(.1, .9)); qN <- apply(M$NL, 1, quantile, c(.1, .9))
  plot(nn, rowMeans(M$L), type='n', ylim=range(c(qL, qN)), log='x', xlab='Number of days, n', ylab='log BF_10',
       main=if (s == 1) 'Data under H0: theta = 0.05' else 'Data under H1: theta = 0.08')
  polygon(c(nn, rev(nn)), c(qL[1, ], rev(qL[2, ])), col=adjustcolor('blue', .15), border=NA)
  polygon(c(nn, rev(nn)), c(qN[1, ], rev(qN[2, ])), col=adjustcolor('red', .15), border=NA)
  lines(nn, rowMeans(M$L), col='blue'); lines(nn, rowMeans(M$NL), col='red'); abline(h=0, lty=3)
  if (s == 1) legend('bottomleft', c('local prior Be(1, 19)', 'non-local moment prior', '10%-90% of replications'),
                     col=c('blue', 'red', 'grey60'), lty=1, lwd=c(1, 1, 6), bty='n', cex=.8)
}
invisible(dev.off())
cat('\nTable 5 - mean log BF_10 over', R, 'replications\n')
k <- c(50, 100, 250, 500, 1000, 2000)
tab5 <- data.frame(n=k, H0_local=rowMeans(H0$L)[k], H0_nonlocal=rowMeans(H0$NL)[k],
                   H1_local=rowMeans(H1$L)[k], H1_nonlocal=rowMeans(H1$NL)[k],
                   # slope of the mean log BF in log n under H0: -1/2 (local), -3/2 (moment prior)
                   slope_local=c(NA, diff(rowMeans(H0$L)[k])/diff(log(k))),
                   slope_nonlocal=c(NA, diff(rowMeans(H0$NL)[k])/diff(log(k))))
print(tab5, digits=3, row.names=FALSE)
write.csv(tab5, '../output/table5_var_bf_sim.csv', row.names=FALSE)
