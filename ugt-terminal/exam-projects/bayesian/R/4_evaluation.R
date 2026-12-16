# Part 4. Common evaluation of the one-day-ahead predictive densities of the return r_t, on the
# window and with the scores shared with the PBF project (log score, CRPS, PIT, value at risk).
# Models: Part 1 (conjugate regression on log RV: sequential, without day dummies, rolling 250 and
# 60 days, and HAR-t, the Student t return scaled by the sequential forecast), Part 3 (SV, SV-t),
# their Bayesian model average and, when present, the forecasts of the PBF project. The Bayes factors of Part 2 are applied to the value at risk of every model.
# Run: Rscript 4_evaluation.R      (after 1_regression.R and 3b_sv_assets.R)
source('functions.R')
p1 <- readRDS('../output/part1_fit.rds'); p3 <- readRDS('../output/part3_sv.rds')
# Optional forecasts of the PBF project: a csv with columns asset, model, date (day forecast),
# m, s, df (location, scale and degrees of freedom of the forecast of log RV, made the day before)
pbf_file <- Sys.getenv('PBF_FORECASTS', '../../pbf/output/forecasts_logrv.csv')
pbf <- if (file.exists(pbf_file)) read.csv(pbf_file) else NULL
if (!is.null(pbf)) pbf$date <- as.Date(pbf$date)
todo <- intersect(names(p1), names(p3))
th0 <- c(.01, .05)                                          # nominal value-at-risk levels
#######################################################################
# Forecasts of every model for the days of the window, as mixtures (see common/scoring.R)
#######################################################################
forecasts <- function(a) {
  f1 <- p1[[a]]; s3 <- p3[[a]]; t <- s3$start:length(s3$r); date <- s3$date[t]
  i <- match(date, f1$Z$date)                               # rows of the Part 1 forecasts
  F <- list()
  for (m in c('S', 'S0', 'R250', 'R60')) {
    g <- f1[[m]]
    F[[c(S='HAR', S0='HAR-nodum', R250='HAR-roll250', R60='HAR-roll60')[m]]] <-
      lapply(i, function(k) mix_logrv(g$m[k], g$s[k], if (length(g$df) > 1) g$df[k] else g$df, f1$c[k]))
  }
  F[['HAR-t']] <- f1$T$mix[i]
  F[['SV']] <- s3$SV$mix[t]; F[['SV-t']] <- s3$SVt$mix[t]
  if (!is.null(pbf)) for (m in unique(pbf$model[pbf$asset == a])) {
    P <- pbf[pbf$asset == a & pbf$model == m, ]; k <- match(date, P$date)
    if (any(is.na(k))) { warning(sprintf('PBF model %s for %s does not cover the window', m, a)); next }
    F[[paste0('PBF-', m)]] <- lapply(seq_along(k), function(j) mix_logrv(P$m[k[j]], P$s[k[j]], P$df[k[j]], f1$c[i[j]]))
  }
  list(date=date, r=s3$r[t], F=F)
}
#######################################################################
# Bayesian model average: weights proportional to exp(sum of past log scores), equal prior
# weights at the start of the window; the forecast is the mixture of the models' mixtures.
#######################################################################
bma <- function(F, LS) {
  M <- length(F); n <- nrow(LS)
  cum <- rbind(0, apply(LS, 2, cumsum))[1:n, , drop=FALSE]
  W <- exp(cum - apply(cum, 1, max)); W <- W/rowSums(W)
  mixes <- lapply(seq_len(n), function(t) {
    f <- lapply(seq_len(M), function(m) F[[m]][[t]])
    list(w=unlist(lapply(seq_len(M), function(m) W[t, m]*f[[m]]$w)), v=unlist(lapply(f, `[[`, 'v')),
         nu=unlist(lapply(f, nu_of)))
  })
  list(W=W, mix=mixes)
}
#######################################################################
# Scores of all models
#######################################################################
ev <- list()
for (a in todo) {
  fc <- forecasts(a); n <- length(fc$r)
  sc <- lapply(fc$F, function(Fm) t(sapply(seq_len(n), function(t) score_one(fc$r[t], Fm[[t]]))))
  LS <- sapply(sc, function(s) s[, 'logscore'])
  B <- bma(fc$F, LS)
  sc[['BMA']] <- t(sapply(seq_len(n), function(t) score_one(fc$r[t], B$mix[[t]])))
  ev[[a]] <- list(date=fc$date, r=fc$r, scores=sc, W=B$W)
  cat(a, 'scored:', n, 'days,', length(sc), 'models\n')
}
saveRDS(ev, '../output/part4_eval.rds')
#######################################################################
# Table 8: scores and value-at-risk tests. For each level theta0, S violations in n days and log
# Bayes factors (H1 vs H0: theta = theta0) with the local and the non-local prior of Part 2;
# negative log BF = evidence for correct coverage. var_ratio: mean r^2 over the mean predicted
# variance (1 if the second moment is calibrated).
#######################################################################
tab8 <- do.call(rbind, lapply(names(ev), function(a) do.call(rbind, lapply(names(ev[[a]]$scores), function(m) {
  s <- ev[[a]]$scores[[m]]; n <- nrow(s); S1 <- sum(s[, 'hit1']); S5 <- sum(s[, 'hit5'])
  data.frame(asset=a, model=m, days=n, logscore=mean(s[, 'logscore']), crps=mean(s[, 'crps']),
             var_ratio=mean(ev[[a]]$r^2)/mean(s[, 'sd']^2),
             hit1=S1/n, lbf1_local=lbf_local(S1, n, .01), lbf1_nonlocal=lbf_nonlocal(S1, n, .01),
             hit5=S5/n, lbf5_local=lbf_local(S5, n, .05), lbf5_nonlocal=lbf_nonlocal(S5, n, .05))
}))))
cat('\nTable 8 - out-of-sample scores of the return forecasts (log score: higher is better; CRPS: lower\n')
cat('is better) and value-at-risk violation rates with log Bayes factors against correct coverage\n')
print(tab8, digits=3, row.names=FALSE)
write.csv(tab8, '../output/table8_evaluation.csv', row.names=FALSE)
#######################################################################
# Table 8b: why the regressions breach their 1% value at risk. On the window, with
# e_t = (y_t - m_t)/s_t the standardized forecast error of log RV of the sequential regression and
# z_t = r_t/sqrt(c_t RV_t) the return standardized by its realized variance:
#   pit99 : share of days with y_t above its 99% predictive quantile (0.01 if calibrated);
#   ratio : mean of r_t^2 over the predicted variance c_t E(RV_t | data) (1 if calibrated);
#   cor   : correlation between e_t and z_t^2 (0 under the mixture, where z_t is independent of RV_t);
#   left1, right1: share of days with the return below the 1% or above the 99% quantile of HAR.
# Then the posterior of HAR-t after the last day: mean and 95% interval of c, probabilities of nu.
#######################################################################
tab8b <- do.call(rbind, lapply(names(ev), function(a) {
  f1 <- p1[[a]]; i <- match(ev[[a]]$date, f1$Z$date); S <- f1$S
  e <- (f1$Z$y[i] - S$m[i])/S$s[i]; z <- f1$Z$r[i]/sqrt(f1$c[i]*f1$Z$rv[i])
  pv <- f1$c[i]*exp(S$m[i] + S$s[i]^2/2)                   # E(RV) under the normal approximation
  T <- f1$T; p <- exp(T$lp - max(T$lp)); p <- p/sum(p); cg <- exp(T$grid$lc)
  qc <- function(a) cg[order(cg)][which(cumsum(p[order(cg)]) >= a)[1]]
  pn <- tapply(p, T$grid$nu, sum)
  u <- ev[[a]]$scores$HAR[, 'pit']
  data.frame(asset=a, pit99=mean(pt(e, S$df[i]) > .99), ratio=mean(f1$Z$r[i]^2/pv), cor=cor(e, z^2),
             left1=mean(u < .01), right1=mean(u > .99),
             c_mean=sum(p*cg), c_lo=qc(.025), c_hi=qc(.975), nu_mode=as.numeric(names(pn)[which.max(pn)]),
             p_nu_le5=sum(pn[as.numeric(names(pn)) <= 5]), p_normal=pn[['Inf']])
}))
cat('\nTable 8b - calibration of the regressions and posterior of HAR-t\n')
print(tab8b, digits=3, row.names=FALSE)
write.csv(tab8b, '../output/table8b_hart.csv', row.names=FALSE)
#######################################################################
# Figures (assets in 'show'): cumulative log score against the sequential regression (= log Bayes
# factor of each model against it), BMA weights, PIT histograms, log BF paths of the 5% VaR test
#######################################################################
show <- intersect(c('BTC', 'SPX'), names(ev)); if (!length(show)) show <- names(ev)[1]
cols <- c(1:6, 'orange', 'purple', 'brown', 'darkgreen')
pdf('../figures/eval_cumlogscore.pdf', width=10, height=4*length(show)); par(mfrow=c(length(show), 2), mar=c(3, 4, 2, 1))
for (a in show) {
  e <- ev[[a]]; LS <- sapply(e$scores, function(s) s[, 'logscore']); C <- apply(LS - LS[, 'HAR'], 2, cumsum)
  matplot(e$date, C, type='l', lty=1, col=cols, xlab='', ylab='cumulative log score minus HAR', main=a); abline(h=0, lty=3)
  legend('bottomleft', colnames(C), col=cols, lty=1, bty='n', cex=.7)
  matplot(e$date, e$W, type='l', lty=1, col=cols, ylim=c(0, 1), xlab='', ylab='BMA weight', main=paste(a, '- model weights'))
}
invisible(dev.off())
pdf('../figures/eval_pit.pdf', width=10, height=2.6*length(show)*2); par(mfrow=c(2*length(show), 4), mar=c(2, 2, 2, 1))
for (a in show) for (m in names(ev[[a]]$scores)) {
  hist(ev[[a]]$scores[[m]][, 'pit'], breaks=seq(0, 1, .05), freq=FALSE, col='grey85', border='white', main=paste(a, m), xlab='', ylab='')
  abline(h=1, col='red')
}
invisible(dev.off())
pdf('../figures/eval_var_bf.pdf', width=10, height=4*length(show)); par(mfrow=c(length(show), 2), mar=c(3, 4, 2, 1))
for (a in show) for (prior in c('local', 'nonlocal')) {
  e <- ev[[a]]; n <- length(e$date)
  L <- sapply(e$scores, function(s) { S <- cumsum(s[, 'hit5']); k <- seq_len(n)
    if (prior == 'local') lbf_local(S, k, .05) else lbf_nonlocal(S, k, .05) })
  matplot(e$date, L, type='l', lty=1, col=cols, xlab='', ylab='log BF, H1 vs theta = 0.05', main=sprintf('%s - VaR 5%%, %s prior', a, prior))
  abline(h=0, lty=3); if (prior == 'local') legend('topleft', colnames(L), col=cols, lty=1, bty='n', cex=.7)
}
invisible(dev.off())
