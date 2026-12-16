# Part 5. Two-action decision on the weekly purchase of the UGT accumulation plan.
# States: theta1 = normal week, theta2 = high-volatility week, where a week is "high" when its
# realized variance (sum of the daily RV over the next w trading days) exceeds the 80% quantile
# of the past weekly values. Actions: d = theta1 (keep the planned purchase) or d = theta2
# (reduce it). Loss as in NotaDecisionExamples.pdf (pp. 7-8):
#   L(theta, d) = l1 I(d = theta1) I(theta = theta2) + l2 I(d = theta2) I(theta = theta1),
# so the Bayes rule reduces the purchase when P(theta2 | data) > l2/(l1 + l2).
# P(theta2 | data) comes from the posterior predictive of the conjugate regression of Part 1:
# (beta, sigma2) drawn from the posterior at the decision day, the next w values of log RV
# simulated with the same regressors, the weekly RV summed. Decisions are taken on the last
# day before each Monday (Sunday for crypto, Friday for the others), on the common window.
# Run: Rscript 5_decision.R [draws=2000]
args <- commandArgs(trailingOnly=TRUE)
S <- if (length(args) > 0) as.integer(args[1]) else 2000
source('functions.R')
p1 <- readRDS('../output/part1_fit.rds')
q_high <- .8                                                # quantile that defines a high week
#######################################################################
# Posterior predictive probability that the next week is high, for one asset
#######################################################################
decide_asset <- function(a) {
  f <- p1[[a]]; Z <- f$Z; w <- f$w; pr <- f$pr; D <- load_daily(a)
  n <- length(Z$y); k <- ncol(Z$X); iB0 <- solve(pr$B0); l0 <- drop(iB0 %*% pr$b0)
  wd <- as.POSIXlt(Z$date)$wday
  # decision days: the next trading day is a Monday (the last day of the data included: its week
  # is still to come, so its realized state is missing)
  nxt <- c(wd[-1], as.POSIXlt(next_days(Z$date[n], 1, w))$wday)
  j <- which(nxt == 1 & Z$date >= eval_start(D$date) - 1)
  # realized weekly RV of the week that follows a decision day (NA if not complete yet)
  wk <- function(i) if (i + w <= n) sum(Z$rv[(i + 1):(i + w)]) else NA
  mondays <- which(wd == 1)
  out <- lapply(j, function(i) {
    past <- mondays[mondays + w - 1 <= i]                   # weeks already observed at day i
    thr <- quantile(sapply(past, function(m) sum(Z$rv[m:(m + w - 1)])), q_high, names=FALSE)
    # NIG posterior after rows 1..i
    X <- Z$X[1:i, , drop=FALSE]; y <- Z$y[1:i]
    K <- iB0 + crossprod(X); lam <- l0 + drop(crossprod(X, y)); b <- solve(K, lam)
    dn <- pr$d0 + sum(y^2) + sum(pr$b0*l0) - sum(b*lam); an <- pr$a0 + i
    s2 <- 1/rgamma(S, an/2, dn/2)
    B <- matrix(b, S, k, byrow=TRUE) + sqrt(s2)*(matrix(rnorm(S*k), S, k) %*% chol(solve(K)))
    # simulate the next w days of log RV (regressors as in design(): lag1, week, month, dummies)
    L <- 4*w; Y <- matrix(D$y[Z$idx[i] - (L - 1):0], S, L, byrow=TRUE)
    fut <- day_dummies(next_days(Z$date[i], w, w), w)       # dummies of the next w days
    for (h in 1:w) {
      c0 <- ncol(Y)
      x1 <- Y[, c0]; xw <- rowMeans(Y[, c0 - (w - 1):0, drop=FALSE]); xm <- rowMeans(Y[, c0 - (L - 1):0, drop=FALSE])
      m <- B[, 1] + B[, 2]*x1 + B[, 3]*xw + B[, 4]*xm
      if (k > 4) m <- m + drop(B[, 5:k, drop=FALSE] %*% fut[h, ])
      Y <- cbind(Y, m + sqrt(s2)*rnorm(S))
    }
    wrv <- rowSums(exp(Y[, L + 1:w, drop=FALSE]))
    c(p=mean(wrv > thr), thr=thr, rv=wk(i), med=median(wrv))
  })
  P <- do.call(rbind, out)
  data.frame(asset=a, date=Z$date[j], p_high=P[, 'p'], threshold=P[, 'thr'], forecast_median=P[, 'med'],
             realized=P[, 'rv'], high=as.numeric(P[, 'rv'] > P[, 'thr']))
}
set.seed(5)
dec <- do.call(rbind, lapply(names(p1), function(a) { cat(a, '\n'); decide_asset(a) }))
write.csv(dec, '../output/decisions.csv', row.names=FALSE)
#######################################################################
# Table 9: realized loss per decision, l1 + l2 = 1, for three ratios; constant rules for
# comparison (always keep: loss l1 in every high week; always reduce: loss l2 in every normal
# week). Brier score of the probabilities against the climatological 1 - q_high.
#######################################################################
kk <- c(.2, .5, .8)                                         # l2/(l1+l2) = threshold of the rule
done <- dec[!is.na(dec$high), ]                             # weeks already observed
tab9 <- do.call(rbind, lapply(split(done, done$asset), function(d) do.call(rbind, lapply(kk, function(k) {
  l1 <- 1 - k; l2 <- k; red <- d$p_high > k
  data.frame(asset=d$asset[1], weeks=nrow(d), high_weeks=mean(d$high), l2_share=k,
             reduce_share=mean(red), loss_bayes=mean(l1*(!red)*d$high + l2*red*(1 - d$high)),
             loss_keep=mean(l1*d$high), loss_reduce=mean(l2*(1 - d$high)),
             brier=mean((d$p_high - d$high)^2), brier_clim=mean((1 - q_high - d$high)^2))
}))))
cat('\nTable 9 - weekly two-action decision: mean realized loss per week (l1 + l2 = 1)\n')
print(tab9, digits=3, row.names=FALSE)
write.csv(tab9, '../output/table9_decision.csv', row.names=FALSE)
#######################################################################
# Figures: probability of a high week against the realized state; loss against l2/(l1+l2)
#######################################################################
show <- intersect(c('BTC', 'SPX'), unique(dec$asset)); if (!length(show)) show <- unique(dec$asset)[1]
pdf('../figures/decision.pdf', width=10, height=3.8*length(show)); par(mfrow=c(length(show), 2), mar=c(4, 4, 2, 1))
for (a in show) {
  d <- done[done$asset == a, ]
  plot(d$date, d$p_high, type='h', col='grey60', ylim=c(0, 1), xlab='', ylab='P(high week | data)', main=a)
  points(d$date[d$high == 1], d$p_high[d$high == 1], pch=19, cex=.5, col='red'); abline(h=.5, lty=3)
  legend('topleft', c('forecast probability', 'week that turned out high'), col=c('grey60', 'red'), lty=c(1, NA), pch=c(NA, 19), bty='n', cex=.8)
  g <- seq(.05, .95, .05)
  L <- sapply(g, function(k) { red <- d$p_high > k; c(bayes=mean((1 - k)*(!red)*d$high + k*red*(1 - d$high)),
                                                      keep=mean((1 - k)*d$high), reduce=mean(k*(1 - d$high))) })
  matplot(g, t(L), type='l', lty=c(1, 2, 3), col=c('blue', 'black', 'black'), xlab='l2/(l1 + l2)', ylab='mean loss per week', main=paste(a, '- realized loss'))
  legend('topright', c('Bayes rule', 'always keep', 'always reduce'), lty=1:3, col=c('blue', 'black', 'black'), bty='n', cex=.8)
}
invisible(dev.off())
