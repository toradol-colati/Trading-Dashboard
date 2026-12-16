# Functions shared by the scripts of the Bayesian project. Usage: source('functions.R')
# Notation as in the course notes: the posterior of the regression coefficients is written
# with a precision matrix K_n and a vector lambda_n, b_n = K_n^{-1} lambda_n (the matrix
# analogue of kappa_n and lambda_n in the normal model of Homework 1).
#######################################################################
here <- function(...) file.path(getwd(), ...)
DATA <- Sys.getenv('EXAM_DATA', '../../data')              # folder with assets.csv and daily/
source(Sys.getenv('EXAM_SCORING', '../../common/scoring.R'))
assets <- read.csv(file.path(DATA, 'assets.csv'))

# Assets whose daily file exists (the collector may not have reached all of them)
available <- function() assets$asset[file.exists(file.path(DATA, 'daily', paste0(assets$asset, '.csv')))]
# First day of the common out-of-sample window (shared with the PBF project): 1 January 2021,
# or the 501st day of the asset when its history starts later (SOL, SUI)
eval_start <- function(dates) max(as.Date('2021-01-01'), sort(dates)[501])

load_daily <- function(a) {
  D <- read.csv(file.path(DATA, 'daily', paste0(a, '.csv')))
  D$date <- as.Date(D$date); D$y <- log(D$rv)               # y = log realized variance
  D
}
#######################################################################
# Regressors: constant, y_{t-1}, mean of y over the previous w days, mean over the previous 4w
# days (w = 7 for crypto, 5 for the other assets) and day-of-week dummies (first day = baseline).
#######################################################################
design <- function(D, w, dummies=TRUE) {
  y <- D$y; n <- length(y); L <- 4*w
  cm <- c(0, cumsum(y))
  avg <- function(t, k) (cm[t] - cm[t-k])/k                 # mean of y_{t-k}, ..., y_{t-1}
  t <- (L+1):n
  X <- cbind(const=1, lag1=y[t-1], week=avg(t, w), month=avg(t, L))
  if (dummies) X <- cbind(X, day_dummies(D$date[t], w))
  list(y=y[t], X=X, date=D$date[t], r=D$r[t], rv=D$rv[t], idx=t)
}
# Day-of-week dummies, Monday = baseline: Tue, ..., Sun for crypto (w = 7), Tue, ..., Fri otherwise
day_dummies <- function(dates, w) {
  wd <- as.POSIXlt(dates)$wday                             # 0 = Sunday, ..., 6 = Saturday
  days <- if (w == 7) c(2:6, 0) else 2:5
  M <- matrix(sapply(days, function(k) as.numeric(wd == k)), length(dates))
  colnames(M) <- c('Sun','Mon','Tue','Wed','Thu','Fri','Sat')[days + 1]; M
}
# The h trading days after 'date' (every day for crypto, Monday to Friday otherwise)
next_days <- function(date, h, w) {
  d <- date + 1:(2*h + 3); if (w == 5) d <- d[!(as.POSIXlt(d)$wday %in% c(0, 6))]; d[1:h]
}
# Regressors of the next day (after the last observation), with the same layout as design()
design_next <- function(D, w, dummies=TRUE) {
  y <- D$y; n <- length(y); L <- 4*w; nxt <- next_days(D$date[n], 1, w)
  x <- c(const=1, lag1=y[n], week=mean(y[n - (w - 1):0]), month=mean(y[n - (L - 1):0]))
  if (dummies) x <- c(x, day_dummies(nxt, w)[1, ])
  list(x=x, date=nxt)
}
#######################################################################
# Normal-Inverse-Gamma prior: beta | sigma2 ~ N(b0, sigma2 B0), sigma2 ~ IG(a0/2, a0 s02/2)
# (a0 prior observations with variance s02). Benchmark prior of the project:
#######################################################################
prior_bench <- function(k, g=1, persist=TRUE, a0=5, s02=.25) {
  b0 <- c(0, if (persist) rep(1/3, 3) else rep(0, 3), rep(0, k-4))
  B0 <- g*diag(c(1, rep(.25, k-1)), k)
  list(b0=b0, B0=B0, a0=a0, d0=a0*s02)
}
#######################################################################
# Sequential (expanding-window) posterior. After observation t the posterior is
#   K_t = K_{t-1} + x_t x_t',  lambda_t = lambda_{t-1} + x_t y_t,  b_t = K_t^{-1} lambda_t,
#   a_t = a_{t-1} + 1,         d_t = d_{t-1} + e_t^2 / f_t,
# with e_t = y_t - x_t'b_{t-1} the one-step forecast error and f_t = 1 + x_t' K_{t-1}^{-1} x_t.
# The predictive of y_{t+1} given data up to t is Student t with a_t degrees of freedom,
# location x_{t+1}'b_t and squared scale (d_t/a_t) f_{t+1}. P = K^{-1} is updated with the
# Sherman-Morrison formula, so no matrix is inverted inside the loop.
# Row t of the output holds the forecast of y_t made with data up to t-1 (m, s, df), the
# posterior after y_t (b, sdb, a, d) and the log predictive density of y_t (lpd).
#######################################################################
nig_seq <- function(y, X, pr) {
  n <- length(y); k <- ncol(X)
  P <- pr$B0; b <- pr$b0; a <- pr$a0; d <- pr$d0
  m <- s <- df <- lpd <- numeric(n); B <- SD <- matrix(0, n, k, dimnames=list(NULL, colnames(X)))
  for (t in seq_len(n)) {
    x <- X[t, ]; Px <- drop(P %*% x); f <- 1 + sum(x*Px)
    m[t] <- sum(x*b); s[t] <- sqrt(d/a*f); df[t] <- a
    e <- y[t] - m[t]
    lpd[t] <- dt(e/s[t], a, log=TRUE) - log(s[t])
    b <- b + Px*e/f; P <- P - outer(Px, Px)/f; a <- a + 1; d <- d + e^2/f
    B[t, ] <- b; SD[t, ] <- sqrt(diag(P)*d/a)               # marginal posterior sd: t with a dof
  }
  list(m=m, s=s, df=df, lpd=lpd, b=B, sdb=SD, a=pr$a0 + seq_len(n), P=P, d=d)
}
# Log marginal likelihood in closed form (multivariate Student t), to check that the sum of the
# one-step log predictive densities equals log m(y) (prediction error decomposition).
nig_logml <- function(y, X, pr) {
  n <- length(y); iB0 <- solve(pr$B0)
  K <- iB0 + crossprod(X); lam <- drop(iB0 %*% pr$b0 + crossprod(X, y)); b <- solve(K, lam)
  dn <- pr$d0 + sum(y^2) + sum(pr$b0*(iB0 %*% pr$b0)) - sum(b*lam)
  an <- pr$a0 + n
  -n/2*log(pi) + .5*(determinant(iB0)$modulus - determinant(K)$modulus) +
    lgamma(an/2) - lgamma(pr$a0/2) + pr$a0/2*log(pr$d0) - an/2*log(dn)
}
# Predictive of a new observation with regressors x: posterior from all the data (W = NULL) or
# from the last W observations; Student t with location m, scale s and df degrees of freedom.
nig_next <- function(y, X, pr, x, W=NULL) {
  if (!is.null(W)) { k <- length(y) - (W - 1):0; y <- y[k]; X <- X[k, , drop=FALSE] }
  iB0 <- solve(pr$B0); K <- iB0 + crossprod(X); lam <- drop(iB0 %*% pr$b0 + crossprod(X, y))
  b <- solve(K, lam); d <- pr$d0 + sum(y^2) + sum(pr$b0*(iB0 %*% pr$b0)) - sum(b*lam); a <- pr$a0 + length(y)
  c(m=sum(x*b), s=sqrt(d/a*(1 + sum(x*solve(K, x)))), df=a)
}
#######################################################################
# Rolling-window posterior: each day the prior is updated with the last W observations only.
# Row t holds the forecast of y_t made with observations t-W, ..., t-1.
#######################################################################
nig_roll <- function(y, X, pr, W) {
  n <- length(y); k <- ncol(X); iB0 <- solve(pr$B0); l0 <- drop(iB0 %*% pr$b0)
  q0 <- sum(pr$b0*l0)
  m <- s <- lpd <- rep(NA, n); B <- matrix(NA, n, k, dimnames=list(NULL, colnames(X)))
  XX <- matrix(0, k, k); Xy <- numeric(k); yy <- 0
  for (t in seq_len(n)) {
    if (t > W) {                                           # forecast of y_t from t-W..t-1
      K <- iB0 + XX; lam <- l0 + Xy; P <- solve(K); b <- drop(P %*% lam)
      d <- pr$d0 + yy + q0 - sum(b*lam); a <- pr$a0 + W
      x <- X[t, ]; m[t] <- sum(x*b); s[t] <- sqrt(d/a*(1 + sum(x*(P %*% x))))
      lpd[t] <- dt((y[t] - m[t])/s[t], a, log=TRUE) - log(s[t]); B[t, ] <- b
    }
    XX <- XX + tcrossprod(X[t, ]); Xy <- Xy + X[t, ]*y[t]; yy <- yy + y[t]^2
    if (t > W) { j <- t - W; XX <- XX - tcrossprod(X[j, ]); Xy <- Xy - X[j, ]*y[j]; yy <- yy - y[j]^2 }
  }
  list(m=m, s=s, df=pr$a0 + W, lpd=lpd, b=B)
}
#######################################################################
# Scale of the return given the realized variance: r_t | RV_t, c ~ N(0, c RV_t).
# With the conjugate prior c ~ IG(ac/2, ac c0/2) the posterior after t days is
#   c | data ~ IG((ac + t)/2, (ac c0 + sum r_i^2/RV_i)/2).
# Row t holds the posterior mean of c with data up to t-1 (used for the forecast of day t).
#######################################################################
c_seq <- function(r, rv, ac=10, c0=1) {
  S <- c(0, cumsum(r^2/rv))[seq_along(r)]; n <- seq_along(r) - 1
  (ac*c0 + S)/(ac + n - 2)
}
#######################################################################
# HAR-t: the return given the forecast of the regression. Turning the forecast of log RV into a
# return density through r | RV ~ N(0, c RV) (mix_logrv in common/scoring.R) gives tails that are
# too thin: on the days when RV turns out higher than forecast, |r|/sqrt(RV) is also larger than
# usual, so the 1% value at risk of the regressions is breached on about 2% of the days (Part 4).
# HAR-t keeps the forecast as the scale of the return and lets the data choose the tails:
#   r_t | data up to t-1 ~ t_nu(0, c exp(m_t)),
# with m_t the forecast of log RV_t of the sequential regression (nig_seq) and (c, nu) unknown.
# Prior uniform on a grid: log c on 300 points between log 0.1 and log 3 (steps of 0.011, a third
# of the posterior standard deviation of log c after eight years of BTC) and nu in {3, ..., 10,
# 12, 15, 20, 30, 50, Inf} (Inf = normal), with the lower bound of the prior of nu in SV-t (a grid
# down to 2.25 lowers the log score of BTC and ETH). The posterior on the grid follows from Bayes'
# rule one day at a time,
#   post_t(c, nu) prop. to post_{t-1}(c, nu) t_nu(r_t; 0, c exp(m_t)),
# so no simulation is needed. The predictive of day t is the mixture of the t densities of the grid
# points weighted by post_{t-1}; points with weight below 1e-6 of the largest are dropped.
# Output: mix[[t]] for t >= from (forecast of day t), the log posterior lp after the last day.
#######################################################################
hart_grid <- function(r, m, from, lc=seq(log(.1), log(3), length.out=300),
                      nus=c(3:10, 12, 15, 20, 30, 50, Inf)) {
  G <- expand.grid(lc=lc, nu=nus); sc <- exp(G$lc/2); lp <- rep(0, nrow(G))
  mix <- vector('list', length(r))
  for (t in seq_along(r)) {
    if (t >= from) mix[[t]] <- hart_pred(list(grid=G, lp=lp), m[t])
    lp <- lp + dt(r[t]/(sc*exp(m[t]/2)), G$nu, log=TRUE) - log(sc)
  }
  list(mix=mix, grid=G, lp=lp)
}
# Predictive mixture with forecast m of log RV and log posterior o$lp on the grid o$grid
hart_pred <- function(o, m) {
  p <- exp(o$lp - max(o$lp)); k <- p > 1e-6
  list(w=p[k]/sum(p[k]), v=exp(o$grid$lc[k] + m), nu=o$grid$nu[k])
}
#######################################################################
# All the Part 1 fits of one asset: sequential posterior (S), the same without day dummies (S0),
# OLS path (O), rolling windows of 60 and 250 days, scale c of the return, the forecasts of the
# day after the data (nxt: one row per model, location, scale and dof of log RV, and c) and the
# HAR-t return model (T).
#######################################################################
fit_part1 <- function(a) {
  w <- assets$week[assets$asset == a]
  D <- load_daily(a); Z <- design(D, w); k <- ncol(Z$X); pr <- prior_bench(k); pr0 <- prior_bench(4)
  f <- list(Z=Z, S=nig_seq(Z$y, Z$X, pr), S0=nig_seq(Z$y, Z$X[, 1:4], pr0), O=ols_path(Z$y, Z$X),
            R60=nig_roll(Z$y, Z$X, pr, 60), R250=nig_roll(Z$y, Z$X, pr, 250), c=c_seq(Z$r, Z$rv), w=w, pr=pr)
  xn <- design_next(D, w)
  f$nxt <- rbind(S=nig_next(Z$y, Z$X, pr, xn$x), S0=nig_next(Z$y, Z$X[, 1:4], pr0, xn$x[1:4]),
                 R250=nig_next(Z$y, Z$X, pr, xn$x, 250), R60=nig_next(Z$y, Z$X, pr, xn$x, 60))
  n <- length(Z$r); f$c_next <- (10*1 + sum(Z$r^2/Z$rv))/(10 + n - 2); f$next_date <- xn$date
  f$T <- hart_grid(Z$r, f$S$m, which(Z$date >= eval_start(D$date))[1])
  f$T$next_mix <- hart_pred(f$T, f$nxt['S', 'm'])
  f
}
#######################################################################
# OLS (= maximum likelihood) on the first t observations, for the comparison with the posterior
#######################################################################
ols_path <- function(y, X, from=3*ncol(X)) {
  n <- length(y); k <- ncol(X); B <- SE <- matrix(NA, n, k, dimnames=list(NULL, colnames(X)))
  XX <- matrix(0, k, k); Xy <- numeric(k); yy <- 0
  for (t in seq_len(n)) {
    XX <- XX + tcrossprod(X[t, ]); Xy <- Xy + X[t, ]*y[t]; yy <- yy + y[t]^2
    if (t >= from) {
      iXX <- solve(XX); b <- drop(iXX %*% Xy); s2 <- (yy - sum(b*Xy))/(t - k)
      B[t, ] <- b; SE[t, ] <- sqrt(diag(iXX)*s2)
    }
  }
  list(b=B, se=SE)
}
#######################################################################
# Scores of a series of forecasts of y (location m, scale s, dof df) turned into return densities
#######################################################################
score_path <- function(r, m, s, df, c, K=50) {
  t(sapply(seq_along(r), function(t) {
    if (is.na(m[t])) return(rep(NA, 8))
    score_one(r[t], mix_logrv(m[t], s[t], if (length(df) > 1) df[t] else df, c[t], K))
  }))
}
#######################################################################
# Fractional Bayes factor (O'Hagan, 1995) of M1 against M0, nested normal linear models with the
# reference prior p(beta, sigma) prop. to 1/sigma. With S_j the residual sum of squares and k_j
# the number of regressors of M_j, integrating the likelihood and its b-th power gives
#   FBF_10 = [G((n-k1)/2)/G((nb-k1)/2)] / [G((n-k0)/2)/G((nb-k0)/2)] (S1/S0)^{-n(1-b)/2}.
#######################################################################
log_fbf <- function(y, X1, X0, b) {
  n <- length(y); k1 <- ncol(X1); k0 <- ncol(X0)
  S1 <- sum(lm.fit(X1, y)$residuals^2); S0 <- sum(lm.fit(X0, y)$residuals^2)
  lgamma((n-k1)/2) - lgamma((n*b-k1)/2) - lgamma((n-k0)/2) + lgamma((n*b-k0)/2) - n*(1-b)/2*log(S1/S0)
}
#######################################################################
# Bayes factors for the violation rate theta of a value-at-risk forecast: S violations in n days,
# H0: theta = th0 against H1 with
#  - a local prior,     theta ~ Be(th0 phi, (1-th0) phi)             (density > 0 at th0)
#  - a non-local prior, g(theta) prop. to (theta-th0)^2 Be(theta; th0 phi, (1-th0) phi)
#    (moment prior: zero density at th0; NonlocalPrior.pdf, Exercise 2).
# Both are written with the Beta moments E1 = A/(A+B), E2 = A(A+1)/((A+B)(A+B+1)).
#######################################################################
lbf_local <- function(S, n, th0, phi=20) {
  A <- th0*phi; B <- (1-th0)*phi
  lbeta(S + A, n - S + B) - lbeta(A, B) - S*log(th0) - (n - S)*log(1 - th0)
}
lbf_nonlocal <- function(S, n, th0, phi=20) {
  A <- th0*phi; B <- (1-th0)*phi
  m2 <- function(A, B) { E1 <- A/(A+B); E2 <- A*(A+1)/((A+B)*(A+B+1)); E2 - 2*th0*E1 + th0^2 }
  lbf_local(S, n, th0, phi) + log(m2(S + A, n - S + B)) - log(m2(A, B))
}
