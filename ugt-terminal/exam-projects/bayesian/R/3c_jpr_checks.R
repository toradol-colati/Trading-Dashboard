# Part 3c. Checks of the sampling experiment of 3a.
# In the cells with CV = 0.1 the posterior of delta is wide and its mean is far from the true value,
# unlike in Table 7 of Jacquier, Polson and Rossi (1994). Either the posterior is like that, or the
# single-move sampler, which mixes slowly when sigv is small, has not converged in 10 000 iterations.
# On the first 8 samples of the cell CV = 0.1, delta = 0.95 the posterior of delta is computed again
#   (b) with chains started at the true parameters and at the true volatilities (10 000 iterations),
#   (c) with chains of 100 000 iterations (first 20 000 discarded, one draw in 10 kept),
#   (d) on a grid, with no Markov chain: the likelihood is estimated by a particle filter on a grid of
#       (mu, delta, sigv), mu = alpha/(1-delta) the mean of log h, and multiplied by the prior.
# In the cell CV = 1, delta = 0.98 the samples whose interval does not contain the true delta are
# estimated again with chains of 50 000 iterations: if the misses come from the length of the chain,
# longer chains cover the true value.
# Run (after 3a): Rscript 3c_jpr_checks.R [cores=4]    (about 40 minutes on 4 cores)
args <- commandArgs(trailingOnly=TRUE)
cores <- if (length(args) > 0) as.integer(args[1]) else 4
source('sv.R'); library(parallel)
dir.create('../figures', showWarnings=FALSE)
out <- readRDS('../output/jpr_sim.rds')
# sample r of cell j, the same as in 3a
jpr_sample <- function(j, r) { set.seed(1000*j + r); p <- out[[j]]$true; sv_sim(500, p[1], p[2], p[3]) }
#######################################################################
# (d) Particle filter estimate of the log likelihood. The same random numbers (Z, V) are used at
# every point of the grid and the particles are sorted before a systematic resampling, so that the
# estimate changes smoothly with the parameters.
#######################################################################
pf_ll <- function(y, mu, d, s, Z, V) {
  n <- length(y); N <- nrow(Z); x <- mu + s/sqrt(1 - d^2)*Z[, 1]; ll <- 0
  for (t in seq_len(n)) {
    if (t > 1) x <- mu + d*(x - mu) + s*Z[, t]
    lw <- -.5*(log(2*pi) + x + y[t]^2*exp(-x)); m <- max(lw); w <- exp(lw - m); sw <- sum(w)
    ll <- ll + m + log(sw/N)
    o <- order(x); x <- x[o]; cs <- cumsum(w[o])/sw
    x <- x[pmin(findInterval((V[t] + 0:(N - 1))/N, cs) + 1, N)]
  }
  ll
}
# prior of 3a in terms of (mu, delta, sigv): alpha = mu (1 - delta) has Jacobian (1 - delta);
# sigv^2 ~ IG(1/2, 0.0025) gives sigv the density IG(sigv^2) 2 sigv
lprior <- function(mu, d, s) dnorm(mu*(1 - d), 0, 10, log=TRUE) + dnorm(d, 0, sqrt(10), log=TRUE) + log(1 - d) +
  .5*log(.0025) - lgamma(.5) - 1.5*log(s^2) - .0025/s^2 + log(2*s)
trap <- function(g) { k <- length(g); w <- numeric(k); h <- diff(g); w[-k] <- w[-k] + h/2; w[-1] <- w[-1] + h/2; w }
dg <- c(seq(-.95, .85, by=.05), .875, .9, .92, .94, .95, .96, .97, .98, .985, .99, .995)
sg <- c(.005, .01, .02, .03, .04, .05, .06, .07, .08, .09, .1, .12, .14, .16, .18, .2, .25, .3, .35, .4, .5)
grid_post <- function(y, N=1000) {
  mg <- mean(log(y^2)) + 1.2704 + seq(-.8, .8, by=.2)       # mu around its moment estimate
  set.seed(99); Z <- matrix(rnorm(N*length(y)), N); V <- runif(length(y))
  G <- expand.grid(mu=mg, d=dg, s=sg)
  lp <- mapply(function(mu, d, s) pf_ll(y, mu, d, s, Z, V) + lprior(mu, d, s), G$mu, G$d, G$s)
  lw <- lp + log(trap(mg))[match(G$mu, mg)] + log(trap(dg))[match(G$d, dg)] + log(trap(sg))[match(G$s, sg)]
  w <- exp(lw - max(lw)); w <- w/sum(w)
  pd <- as.numeric(tapply(w, G$d, sum)); cdf <- cumsum(pd)  # posterior probabilities of the grid values of delta
  list(pd=pd, mean=sum(dg*pd), lo=dg[which(cdf >= .025)[1]], hi=dg[which(cdf >= .975)[1]],
       edge=sum(w[G$mu %in% range(mg)]))                     # mass at the ends of the grid of mu
}
#######################################################################
# Cell CV = 0.1, delta = 0.95: (b), (c) and (d) on samples 1 to 8
#######################################################################
j <- 8; R <- 8; tr <- out[[j]]$true; E <- out[[j]]$est
jobs <- expand.grid(r=1:R, what=c('truth', 'long', 'grid'), stringsAsFactors=FALSE)
res <- mclapply(seq_len(nrow(jobs)), function(k) {
  r <- jobs$r[k]; s <- jpr_sample(j, r)
  if (jobs$what[k] == 'grid') return(grid_post(s$y))
  set.seed(77 + r)
  f <- if (jobs$what[k] == 'truth') sv_mcmc(s$y, n_iter=10000, burn=2000, init=list(h=s$h, th=unname(tr)))
       else sv_mcmc(s$y, n_iter=100000, burn=20000, thin=10)
  D <- f$draws[, 'delta']; list(mean=mean(D), lo=unname(quantile(D, .025)), hi=unname(quantile(D, .975)), draws=D)
}, mc.cores=cores, mc.preschedule=FALSE)
get <- function(what, v) sapply(res[jobs$what == what], `[[`, v)
chk <- data.frame(sample=1:R, chain_mean=E[1:R, 'bayes.delta'], chain_lo=E[1:R, 'lo.delta'], chain_hi=E[1:R, 'hi.delta'],
                  truth_mean=get('truth', 'mean'), truth_lo=get('truth', 'lo'), truth_hi=get('truth', 'hi'),
                  long_mean=get('long', 'mean'), long_lo=get('long', 'lo'), long_hi=get('long', 'hi'),
                  grid_mean=get('grid', 'mean'), grid_lo=get('grid', 'lo'), grid_hi=get('grid', 'hi'),
                  grid_edge=get('grid', 'edge'), qml=E[1:R, 'qml.delta'])
print(round(chk, 3), row.names=FALSE)
write.csv(chk, '../output/jpr_check_lowcv.csv', row.names=FALSE)
# Figure: for each sample, histogram of the draws of the long chain, posterior on the grid (line)
# and true delta (dashed)
long <- res[jobs$what == 'long']; grd <- res[jobs$what == 'grid']; wd <- trap(dg)
pdf('../figures/jpr_lowcv.pdf', width=10, height=4.6); par(mfrow=c(2, 4), mar=c(4, 4, 2, 1))
for (r in 1:R) {
  dens <- grd[[r]]$pd/wd                                     # density at the grid points
  h <- hist(long[[r]]$draws, breaks=seq(-1, 1, by=.05), plot=FALSE)
  plot(h, freq=FALSE, col='grey85', border='grey60', xlim=c(-1, 1), ylim=c(0, max(dens, h$density)),
       main=paste('sample', r), xlab=expression(delta), ylab='posterior')
  lines(dg, dens, lwd=2); abline(v=tr[2], lty=2)
}
invisible(dev.off())
#######################################################################
# Cell CV = 1, delta = 0.98: samples whose 95% interval misses the true delta, chains of 50 000
#######################################################################
j <- 6; tr <- out[[j]]$true; E <- out[[j]]$est
miss <- which(!(E[, 'lo.delta'] <= tr[2] & E[, 'hi.delta'] >= tr[2]))
res6 <- mclapply(miss, function(r) {
  s <- jpr_sample(j, r); set.seed(r)
  D <- sv_mcmc(s$y, n_iter=50000, burn=10000, thin=5)$draws[, 'delta']
  c(mean=mean(D), lo=unname(quantile(D, .025)), hi=unname(quantile(D, .975)))
}, mc.cores=cores)
L <- do.call(rbind, res6)
chk6 <- data.frame(sample=miss, chain_mean=E[miss, 'bayes.delta'], chain_lo=E[miss, 'lo.delta'], chain_hi=E[miss, 'hi.delta'],
                   long_mean=L[, 'mean'], long_lo=L[, 'lo'], long_hi=L[, 'hi'], long_covers=L[, 'lo'] <= tr[2] & L[, 'hi'] >= tr[2])
print(round(chk6, 3), row.names=FALSE)
cat(sprintf('cell CV = 1, delta = 0.98: %d intervals of 200 miss the true delta; with 50 000 iterations %d of them cover it\n',
            length(miss), sum(chk6$long_covers)))
write.csv(chk6, '../output/jpr_check_cell6.csv', row.names=FALSE)
