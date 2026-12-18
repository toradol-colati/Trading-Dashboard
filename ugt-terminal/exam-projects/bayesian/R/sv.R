# Stochastic volatility model of Jacquier, Polson and Rossi (1994), JPR below:
#   y_t = sqrt(h_t) eps_t,   log h_t = alpha + delta log h_{t-1} + sigv v_t,   eps_t, v_t iid N(0,1)
# with |delta| < 1 and log h_1 drawn from the stationary law N(alpha/(1-delta), sigv^2/(1-delta^2)).
# Usage: source('sv.R')
#######################################################################
sv_sim <- function(n, alpha, delta, sigv, burn=500) {
  x <- numeric(n + burn); x[1] <- rnorm(1, alpha/(1-delta), sigv/sqrt(1-delta^2))
  for (t in 2:(n + burn)) x[t] <- alpha + delta*x[t-1] + sigv*rnorm(1)
  x <- x[-(1:burn)]
  list(y=exp(x/2)*rnorm(n), h=exp(x))
}
# Moments of h implied by the parameters: E(h) and Var(h)/E(h)^2 (the "CV" of JPR's design)
sv_moments <- function(alpha, delta, sigv) {
  mu <- alpha/(1-delta); s2 <- sigv^2/(1-delta^2)
  c(Eh=exp(mu + s2/2), CV=exp(s2) - 1)
}
# Parameters that give a chosen E(h), CV and delta (JPR's sampling design)
sv_design <- function(Eh, CV, delta) {
  s2 <- log(1 + CV); c(alpha=(1-delta)*(log(Eh) - s2/2), delta=delta, sigv=sqrt(s2*(1-delta^2)))
}
#######################################################################
# Priors: (alpha, delta) ~ N(0, diag(100, 10)) truncated to |delta| < 1,
#         sigv^2 ~ IG(nu0/2, nu0 s0^2/2) with nu0 = 1, s0^2 = 0.005 (vague)
#######################################################################
sv_prior <- function() list(m0=c(0, 0), V0=diag(c(100, 10)), nu0=1, S0=.005)

# log density of log h_1 under the stationary law (used in the Metropolis corrections below)
lstat <- function(x1, a, d, s) dnorm(x1, a/(1-d), s/sqrt(1-d^2), log=TRUE)

#######################################################################
# Draw of the volatilities. Given its neighbours, h_t has the density (JPR)
#   p(h_t | .) prop. to h_t^{-3/2} exp(-y_t^2/(2 h_t)) exp(-(log h_t - mu_t)^2/(2 s2_t)),
#   mu_t = (alpha(1-delta) + delta(log h_{t-1} + log h_{t+1}))/(1+delta^2), s2_t = sigv^2/(1+delta^2),
# and at the ends mu_1 = alpha + delta log h_2, mu_T = alpha + delta log h_{T-1}, s2 = sigv^2.
# Blanket: an inverse gamma IG(phi, theta) that multiplies the likelihood kernel (an IG kernel
# with shape -1/2 and scale y^2/2) by an IG matching the mean and variance of the lognormal:
#   phi_LN = (2e^{s2} - 1)/(e^{s2} - 1),  theta_LN = (phi_LN - 1) exp(mu + s2/2),
#   phi = phi_LN + 1/2,  theta = y^2/2 + theta_LN.
# Accept-reject Metropolis-Hastings (Tierney, 1994): draws from q are accepted with probability
# min(1, p/(c q)), with c = 1.1 (p/q) at the mode of q, then a Metropolis step against the
# current value makes the chain exact even where p > c q. Sites with odd and even t are
# conditionally independent given the others, so each half is drawn at once (a cyclic scan).
#######################################################################
draw_h <- function(h, y, a, d, s) {
  n <- length(h); x <- log(h)
  for (par in 1:2) {
    i <- seq(par, n, by=2)
    xl <- c(NA, x)[i]; xr <- c(x, NA)[i + 1]                # log h_{t-1}, log h_{t+1}
    mu <- (a*(1-d) + d*(xl + xr))/(1 + d^2); s2 <- rep(s^2/(1 + d^2), length(i))
    e1 <- i == 1; eT <- i == n
    mu[e1] <- a + d*xr[e1]; mu[eT] <- a + d*xl[eT]; s2[e1 | eT] <- s^2
    yy <- y[i]^2/2
    phiLN <- (2*exp(s2) - 1)/(exp(s2) - 1); phi <- phiLN + .5
    th <- yy + (phiLN - 1)*exp(mu + s2/2)
    lp <- function(h) -1.5*log(h) - yy/h - (log(h) - mu)^2/(2*s2)
    lq <- function(h) -(phi + 1)*log(h) - th/h
    hm <- th/(phi + 1); lc <- log(1.1) + lp(hm) - lq(hm)  # log c
    # accept-reject step (repeated until every site has a draw)
    L <- length(i); hs <- rep(NA, L); todo <- rep(TRUE, L)
    for (k in 1:100) {
      hp <- 1/rgamma(L, shape=phi, rate=th)                # a proposal for every site
      ok <- todo & (log(runif(L)) < pmin(0, lp(hp) - lq(hp) - lc))
      hs[ok] <- hp[ok]; todo <- todo & !ok
      if (!any(todo)) break
    }
    hs[todo] <- exp(x[i][todo])                             # (never reached in practice)
    # Metropolis-Hastings step against the current value
    hc <- exp(x[i]); lpc <- lp(hc); lps <- lp(hs)
    lacc <- (lps + pmin(lpc, lc + lq(hc))) - (lpc + pmin(lps, lc + lq(hs)))
    acc <- log(runif(length(i))) < lacc
    x[i[acc]] <- log(hs[acc])
  }
  exp(x)
}
#######################################################################
# Draw of the parameters given the volatilities: the regression of x_t = log h_t on x_{t-1},
# t = 2..T, gives the usual normal and inverse gamma conditionals; the stationary density of
# x_1 is added by a Metropolis-Hastings correction.
#######################################################################
draw_par <- function(h, a, d, s, pr) {
  x <- log(h); n <- length(x); Z <- cbind(1, x[-n]); z <- x[-1]
  # (alpha, delta) | sigv
  V <- solve(solve(pr$V0) + crossprod(Z)/s^2)
  m <- drop(V %*% (solve(pr$V0, pr$m0) + crossprod(Z, z)/s^2))
  repeat { ab <- m + drop(t(chol(V)) %*% rnorm(2)); if (abs(ab[2]) < 1) break }
  if (log(runif(1)) < lstat(x[1], ab[1], ab[2], s) - lstat(x[1], a, d, s)) { a <- ab[1]; d <- ab[2] }
  # sigv^2 | alpha, delta
  e <- z - a - d*x[-n]
  s2 <- 1/rgamma(1, shape=(pr$nu0 + n - 1)/2, rate=(pr$S0 + sum(e^2))/2)
  if (log(runif(1)) < lstat(x[1], a, d, sqrt(s2)) - lstat(x[1], a, d, s)) s <- sqrt(s2)
  c(a, d, s)
}
#######################################################################
# Gibbs sampler. Returns the draws after burn-in (with xT = log h_T, so that each row is a draw
# from the joint posterior of the parameters and of the last volatility) and the posterior mean of h_t.
# fat = TRUE gives the fat-tailed model of Jacquier, Polson and Rossi (2004):
#   y_t = sqrt(h_t lambda_t) eps_t,  lambda_t ~ IG(nu/2, nu/2), so that y_t | h_t ~ t_nu(0, h_t),
# with a discrete uniform prior on nu in {3, ..., 40}. Given lambda, the h step is the one above
# applied to y_t / sqrt(lambda_t). Then nu and lambda are drawn in one block: first nu from
# p(nu | h, y), proportional to prod_t t_nu(y_t / sqrt(h_t)) (lambda integrated out), then
# lambda_t | nu, h, y ~ IG((nu+1)/2, (nu + y_t^2/h_t)/2). Drawing nu given lambda instead would
# leave the chain stuck, because with thousands of lambda_t the two are almost collinear.
#######################################################################
sv_mcmc <- function(y, n_iter=5000, burn=1000, pr=sv_prior(), init=NULL, thin=1, fat=FALSE) {
  n <- length(y)
  if (is.null(init)) {                                      # start: smoothed y^2 and its AR(1) fit
    h <- pmax(stats::filter(y^2, rep(1/11, 11), sides=2), var(y)/100)
    h[is.na(h)] <- var(y); x <- log(h)
    d <- min(.95, max(.5, cor(x[-1], x[-n]))); a <- mean(x)*(1-d)
    init <- list(h=h, th=c(a, d, sd(x[-1] - a - d*x[-n])))
  }
  h <- init$h; th <- init$th; nus <- 3:40
  nu <- if (!fat) Inf else if (is.null(init$nu)) 10 else init$nu
  lam <- if (fat && length(init$lam) == n) init$lam else rep(1, n)
  keep <- seq(burn + 1, n_iter, by=thin)
  out <- matrix(NA, length(keep), 5, dimnames=list(NULL, c('alpha','delta','sigv','nu','xT')))
  hsum <- numeric(n); j <- 0
  for (it in seq_len(n_iter)) {
    h <- draw_h(h, y/sqrt(lam), th[1], th[2], th[3])
    th <- draw_par(h, th[1], th[2], th[3], pr)
    if (fat) {                                              # (nu, lambda) | h in one block
      z <- y/sqrt(h)                                         # sum_t log t_nu(z_t), for all nu at once
      lp <- n*(lgamma((nus + 1)/2) - lgamma(nus/2) - log(nus)/2) - (nus + 1)/2*colSums(log1p(outer(z^2, 1/nus)))
      nu <- nus[sample.int(length(nus), 1, prob=exp(lp - max(lp)))]
      lam <- 1/rgamma(n, shape=(nu + 1)/2, rate=(nu + z^2)/2)
    }
    if (it > burn && (it - burn - 1) %% thin == 0) { j <- j + 1; out[j, ] <- c(th, nu, log(h[n])); hsum <- hsum + h }
  }
  list(draws=out, hmean=hsum/j, last=list(h=h, th=th, nu=nu, lam=lam))
}
#######################################################################
# Quasi-maximum likelihood (Harvey, Ruiz and Shephard, 1994): log y_t^2 = x_t + log eps_t^2,
# with log eps_t^2 treated as N(-1.2704, pi^2/2); Kalman filter for x_t, likelihood maximised by optim.
# Prices move by ticks, so a daily return can be exactly zero (SOL, SUI and ETH have a few such
# days) and log y^2 = -Inf. As in Kim, Shephard and Chib (1998) a small offset is added to y^2,
# here 'offset' times the sample variance (1e-4: about 0.001 for BTC in percent, the value of KSC),
# which changes only the days with |y| below 1% of its standard deviation. offset = 0 gives the
# plain estimator of Harvey, Ruiz and Shephard, used in the sampling experiment.
# When the volatility varies little the quasi-likelihood is almost flat in delta and BFGS stops
# close to where it starts, so the estimate would depend on the starting value (in the sampling
# experiment, a start at the true delta would favour QML): the optimum is the best of several
# starting values of delta.
#######################################################################
sv_qml <- function(y, offset=1e-4, starts=c(.3, .6, .9, .97, .995)) {
  z <- log(y^2 + offset*var(y)) + 1.2704; H <- pi^2/2
  nll <- function(p) {
    a <- p[1]; d <- tanh(p[2]); s2 <- exp(2*p[3])
    m <- a/(1-d); P <- s2/(1-d^2); ll <- 0
    for (t in seq_along(z)) {
      F <- P + H; v <- z[t] - m; ll <- ll - .5*(log(2*pi*F) + v^2/F)
      m <- m + P/F*v; P <- P - P^2/F                         # update
      m <- a + d*m; P <- d^2*P + s2                          # predict
    }
    -ll
  }
  fits <- lapply(starts, function(d0) optim(c((1-d0)*mean(z), atanh(d0), log(.3)), nll, method='BFGS'))
  o <- fits[[which.min(sapply(fits, `[[`, 'value'))]]
  c(alpha=o$par[1], delta=tanh(o$par[2]), sigv=exp(o$par[3]))
}
#######################################################################
# Predictive density of y from particles x (log variances) and nu: N particles sorted by x and
# grouped in K components of equal weight, each a t density (normal if nu = Inf) with the mean
# variance and the mean nu of its group.
#######################################################################
pf_mix <- function(x, nu, K=100) {
  N <- length(x); o <- order(x); g <- ceiling(seq_len(N)*K/N)
  list(w=tabulate(g)/N, v=as.numeric(tapply(exp(x[o]), g, mean)), nu=as.numeric(tapply(nu[o], g, mean)))
}
# Forecast of the next day from the state left by sv_pf
pf_next <- function(st, K=100) pf_mix(st$a + st$d*st$x + st$s*rnorm(length(st$x)), st$nu, K)
#######################################################################
# Bootstrap particle filter (Gordon, Salmond and Smith, 1993) for x_t = log h_t, with the
# parameters of each particle drawn from the MCMC posterior (fixed during the run, but carried
# along by the resampling, so that their weights are updated by the new data).
# Returns, for each t, the one-step predictive density of y_t as a mixture of K components
# (particles grouped by their variance; Student t components when nu < Inf), the filtered mean
# of x_t and the log predictive density of y_t (computed with all particles).
#######################################################################
sv_pf <- function(y, draws=NULL, N=2000, store_mix=TRUE, K=100, from_end=FALSE, state=NULL) {
  n <- length(y)
  if (is.null(state)) {
    P <- draws[sample(nrow(draws), N, replace=TRUE), , drop=FALSE]
    a <- P[, 'alpha']; d <- P[, 'delta']; s <- P[, 'sigv']
    nu <- if ('nu' %in% colnames(P)) P[, 'nu'] else rep(Inf, N)
    # start: the stationary law, or (from_end = TRUE, forecasting after the estimation sample)
    # the joint posterior draws of (parameters, log h_T)
    x <- if (from_end) P[, 'xT'] else rnorm(N, a/(1-d), s/sqrt(1-d^2))
  } else {                                                     # continue a previous run
    x <- state$x; a <- state$a; d <- state$d; s <- state$s; nu <- state$nu; N <- length(x)
  }
  lpd <- xf <- numeric(n); mix <- vector('list', if (store_mix) n else 0)
  for (t in seq_len(n)) {
    x <- a + d*x + s*rnorm(N)                                  # predict x_t
    if (store_mix) mix[[t]] <- pf_mix(x, nu, K)                # predictive of y_t
    lw <- dt(y[t]/exp(x/2), nu, log=TRUE) - x/2; mx <- max(lw)
    lpd[t] <- mx + log(mean(exp(lw - mx)))
    w <- exp(lw - mx); w <- w/sum(w); xf[t] <- sum(w*x)
    k <- sample.int(N, N, replace=TRUE, prob=w)               # multinomial resampling
    x <- x[k]; a <- a[k]; d <- d[k]; s <- s[k]; nu <- nu[k]
  }
  list(lpd=lpd, xf=xf, mix=mix, state=list(x=x, a=a, d=d, s=s, nu=nu))
}
#######################################################################
# Out-of-sample forecasts, built or extended day by day (the daily run on the server calls it with
# the state saved the day before). o holds: start (first day of the window), lpd (log predictive
# density of each day), xf (filtered mean of log h_t), mix (predictive mixtures), post (posterior
# means at each re-estimation), est (day of the last re-estimation), draws and last (draws and last
# state of that chain), pf (particles after the last day processed), done (that day), next_mix
# (forecast of the day after the data). Every B days the parameters are re-estimated by MCMC on
# all the data before, with a warm start from the previous chain extended with the filtered
# volatilities; in between, the particle filter carries on from its last state. save, if given,
# is called with the state after each block of days, so that an interrupted run can resume.
#######################################################################
sv_extend <- function(o, y, fat, iter=10000, B=250, N=2000, save=NULL) {
  n <- length(y)
  if (is.null(o$done)) { o$lpd <- o$xf <- rep(NA, n); o$mix <- vector('list', n); o$done <- o$start - 1 }
  if (length(o$lpd) < n) {                                  # new days: extend the containers
    k <- (length(o$lpd) + 1):n; o$lpd[k] <- NA; o$xf[k] <- NA; o$mix[k] <- list(NULL)
  }
  t <- o$done + 1
  while (t <= n) {
    if (is.null(o$est) || t - o$est >= B) {                 # re-estimate on y_1, ..., y_{t-1}
      init <- NULL
      if (!is.null(o$last)) {
        m <- (length(o$last$h) + 1):(t - 1)
        init <- list(h=c(o$last$h, exp(o$xf[m])), th=o$last$th, nu=o$last$nu, lam=c(o$last$lam, rep(1, length(m))))
      }
      f <- sv_mcmc(y[1:(t - 1)], iter, iter/5, init=init, fat=fat)
      o$last <- f$last; o$est <- t; o$draws <- f$draws; o$pf <- NULL
      o$post <- rbind(o$post, c(t=t, colMeans(f$draws[, c('alpha', 'delta', 'sigv', 'nu')])))
    }
    b <- t:min(n, o$est + B - 1)                            # days until the next re-estimation
    p <- if (is.null(o$pf)) sv_pf(y[b], o$draws, N, from_end=TRUE) else sv_pf(y[b], state=o$pf)
    o$lpd[b] <- p$lpd; o$xf[b] <- p$xf; o$mix[b] <- p$mix; o$pf <- p$state
    o$done <- max(b); t <- o$done + 1
    if (!is.null(save)) save(o)
  }
  o$next_mix <- pf_next(o$pf)
  o
}
# State of sv_extend taken back to the day before the block that contains day k, when the data
# from day k on have changed. In the last block the chain is kept and the particle filter is run
# again from its start; an earlier block is estimated again, since only the last chain is kept.
sv_rewind <- function(o, k) {
  if (is.null(o$post)) return(NULL)
  t0 <- o$post[o$post[, 't'] <= k, 't']
  if (length(t0) == 0) return(NULL)
  t0 <- max(t0); keep <- seq_len(t0 - 1)
  o$lpd <- o$lpd[keep]; o$xf <- o$xf[keep]; o$mix <- o$mix[keep]
  o$done <- t0 - 1; o$pf <- o$next_mix <- NULL
  if (t0 < o$est) {
    o$post <- o$post[o$post[, 't'] < t0, , drop=FALSE]
    o$est <- o$draws <- o$last <- NULL
  }
  o
}
#######################################################################
# Inefficiency factor of a chain, 1 + 2 sum_k w_k rho_k (Bartlett weights, bandwidth L):
# the number of draws that are worth one independent draw (Kim, Shephard and Chib, 1998, use it
# to compare samplers for this model).
#######################################################################
ineff <- function(z, L=min(500, length(z) %/% 4)) {
  if (!isTRUE(sd(z) > 0)) return(NA)
  rho <- acf(z, L, plot=FALSE)$acf[-1]
  1 + 2*sum((1 - seq_len(L)/(L + 1))*rho)
}
