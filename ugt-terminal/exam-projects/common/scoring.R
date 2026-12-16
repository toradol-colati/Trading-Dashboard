# Scoring of one-day-ahead predictive densities of the daily return (shared by the PBF and the
# Bayesian projects). Every model writes its forecast of r_{t+1} as a mixture of zero-mean
# Student t densities,
#   p(r) = sum_k w_k t_{nu_k}(r; 0, v_k),   sum_k w_k = 1,
# where v_k is the squared scale and nu_k = Inf gives a normal component, so that all models
# are scored with the same code. A forecast is a list f = list(w, v, nu); nu may be omitted
# (all components normal). A model that forecasts the log realized variance y = log RV with a
# location-scale density (normal or Student t) gets its mixture from mix_logrv(): K equally
# weighted nodes at the quantiles (k - 1/2)/K of the forecast of y, and r | RV ~ N(0, c RV),
# where c is the ratio between E(r^2) and E(RV) (see the project notes).
# Usage: source('../common/scoring.R')
#######################################################################
mix_logrv <- function(m, s, df=Inf, c=1, K=50) {
  # m, s, df: location, scale and degrees of freedom of the forecast of y = log RV
  q <- (seq_len(K) - .5)/K
  y <- m + s*(if (is.finite(df)) qt(q, df) else qnorm(q))
  list(w=rep(1/K, K), v=c*exp(y), nu=rep(Inf, K))
}
nu_of <- function(f) if (is.null(f$nu)) rep(Inf, length(f$w)) else rep_len(f$nu, length(f$w))
dmix <- function(r, f) { s <- sqrt(f$v); sum(f$w*dt(r/s, nu_of(f))/s) }
# distribution function, vectorised in r
pmix <- function(r, f) {
  s <- sqrt(f$v); nu <- nu_of(f)
  colSums(f$w*matrix(pt(outer(1/s, r), nu), length(s)))
}
qmix <- function(p, f) {
  lim <- 50*sqrt(max(f$v))
  uniroot(function(r) pmix(r, f) - p, c(-lim, lim), tol=1e-10)$root
}
# Continuous ranked probability score, CRPS(F, r) = int (F(z) - 1{z >= r})^2 dz.
# Normal mixture: closed form of Grimit, Gneiting, Berrocal and Johnson (2006),
#   CRPS = sum_k w_k A(r, v_k) - 1/2 sum_j sum_k w_j w_k A(0, v_j + v_k),
#   A(mu, s2) = 2 s phi(mu/s) + mu (2 Phi(mu/s) - 1),  s = sqrt(s2).
# Mixtures with Student t components: the integral is computed numerically, split at r.
crps_mix <- function(r, f) {
  if (all(is.infinite(nu_of(f)))) {
    A <- function(mu, s2) { s <- sqrt(s2); 2*s*dnorm(mu/s) + mu*(2*pnorm(mu/s) - 1) }
    return(sum(f$w*A(r, f$v)) - .5*sum(outer(f$w, f$w)*A(0, outer(f$v, f$v, '+'))))
  }
  lo <- integrate(function(z) pmix(z, f)^2, -Inf, r, rel.tol=1e-8)$value
  hi <- integrate(function(z) (1 - pmix(z, f))^2, r, Inf, rel.tol=1e-8)$value
  lo + hi
}
# All scores of one forecast f for the realized return r (sd: standard deviation of the
# forecast, infinite when a component has nu <= 2)
score_one <- function(r, f) {
  v1 <- qmix(.01, f); v5 <- qmix(.05, f); nu <- nu_of(f)
  vr <- sum(f$w*f$v*ifelse(is.finite(nu), nu/(nu - 2), 1))
  c(logscore=log(dmix(r, f)), crps=crps_mix(r, f), pit=pmix(r, f),
    var1=v1, var5=v5, hit1=as.numeric(r < v1), hit5=as.numeric(r < v5), sd=sqrt(vr))
}
