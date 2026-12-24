#!/usr/bin/env Rscript
# NA 1 - La rete dei fondi: quali fondi sono la stessa cosa, quali società sono in mano a tutti, che cosa succede a
# un fondo quando gli altri devono vendere.
#
# Nodi      fondi azionari registrati negli Stati Uniti (elenco scritto a mano, più i fondi letti per il portafoglio).
# Legami    tra un fondo e le società che possiede, pesati con la quota del patrimonio (rete bipartita). Tra due fondi:
#           sovrapposizione dei portafogli; il legame è confermato se le società in comune sono più di quante ne dà una
#           rete casuale con gli stessi numeri di società per fondo e di fondi per società (Benjamini-Hochberg).
# Date      una rete per ogni fine trimestre letto; l'ultima è quella mostrata, le altre dicono che cosa cambia.
# Ingresso  <lavoro>/holdings.csv.gz  date, fund, issuer (numero), w (quota del patrimonio)
#           <lavoro>/funds.csv        date, fund, assets (patrimonio netto in dollari)
#           <lavoro>/portfolio.csv    issuer, x (quota del portafoglio di chi usa la pagina); può mancare
#           <lavoro>/spec.json        alpha, runs, sticks (fondi di misura in ordine di preferenza), base, caps (valore in
#                                     dollari di tutto il mercato a ogni data; può mancare, del tutto o per una data)
# Uscita    <lavoro>/study_r.json
#
# Uso: Rscript na1_funds.R <cartella di lavoro>

source("lib.R")
source("na1_lib.R")

args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 1L) stop("uso: Rscript na1_funds.R <cartella di lavoro>")
work <- args[1]
spec <- fromJSON(file.path(work, "spec.json"))
ALPHA <- as.numeric(spec$alpha)
RUNS <- as.integer(spec$runs)
TOP_CROWD <- 300L

H <- xn_read_gz(file.path(work, "holdings.csv.gz"), list(character = c("date", "fund"), integer = "issuer", numeric = "w"))
Fd <- fread(file.path(work, "funds.csv"), encoding = "UTF-8", colClasses = list(character = c("date", "fund"), numeric = "assets"))
if (!nrow(H) || !nrow(Fd)) stop("nessun rendiconto da mettere in rete")
H[, issuer := as.character(issuer)]
pf <- file.path(work, "portfolio.csv")
X <- if (file.exists(pf)) fread(pf, colClasses = list(character = "issuer", numeric = "x")) else data.table(issuer = character(), x = numeric())
dates <- sort(unique(Fd$date))
latest <- dates[length(dates)]

# una data: rete, legami confermati, famiglie, affollamento, vendite forzate
one_date <- function(d, full = FALSE) {
  f <- Fd[date == d][order(fund)]
  W <- na1_matrix(H[date == d], f$fund)
  A <- setNames(f$assets, f$fund)
  B <- (W > 0) * 1
  fit <- na1_bicm(B)
  pairs <- na1_validate(B, fit, ALPHA)
  O <- na1_overlap(W)
  pairs[, overlap := O[cbind(match(a, f$fund), match(b, f$fund))]]
  fam <- na1_families(pairs, O, f$fund)
  crowd <- na1_crowding(W, A)
  top10 <- sum(sort(crowd$share, decreasing = TRUE)[seq_len(min(10L, nrow(crowd)))])
  press <- NULL
  sizes <- NULL
  dropped <- character()
  cap <- if (is.null(spec$caps[[d]])) NA_real_ else as.numeric(spec$caps[[d]])
  if (spec$base %in% f$fund) {
    sizes <- na1_sizes(W, spec$sticks, spec$base)
    if (is.finite(cap)) {
      # una società di cui i fondi dell'elenco avrebbero più di tutte le azioni in circolazione ha una grandezza
      # sbagliata (titoli della stessa società non riconosciuti come tali, o un peso minimo nel fondo di misura):
      # esce dal conto delle vendite e la pagina dice quante sono
      owned <- crowd$held / (sizes$size[crowd$issuer] * cap)
      dropped <- crowd$issuer[which(is.finite(owned) & owned > 1)]
      sizes$size[dropped] <- NA_real_
    }
    press <- na1_pressure(W, A, sizes$size)
  }
  row <- list(date = d, funds = nrow(f), issuers = ncol(W), links = sum(B), pairs = nrow(pairs), kept = sum(pairs$keep),
              mean_overlap = if (nrow(pairs)) mean(pairs$overlap) else NA_real_, families = max(fam$family),
              unlinked = sum(fam$family == 0L), modularity = fam$modularity, assets = sum(A), equity = sum(A * rowSums(W)),
              top10_share = top10, effective = if (sum(crowd$share^2) > 0) 1 / sum(crowd$share^2) else NA_real_,
              all = if (is.null(press)) NA_real_ else press$all, cap = cap, dropped = length(dropped),
              covered = if (is.null(press)) NA_real_ else sum(A * rowSums(W) * press$covered, na.rm = TRUE) / sum(A * rowSums(W)),
              bicm_iterations = fit$iterations, bicm_error = fit$error)
  if (!full) return(list(row = row, family = fam$family))
  list(row = row, family = fam$family, f = f, W = W, A = A, fit = fit, pairs = pairs, O = O, fam = fam, crowd = crowd, press = press, sizes = sizes,
       dropped = dropped)
}

rows <- list()
prev <- NULL
for (d in dates) {
  r <- one_date(d, full = d == latest)
  r$row$nmi_prev <- if (is.null(prev)) NA_real_ else xn_nmi(prev, r$family)
  r$row$common_prev <- if (is.null(prev)) NA_integer_ else length(intersect(names(prev), names(r$family)))
  prev <- r$family
  rows[[d]] <- r$row
  if (d == latest) last <- r
  xn_log(d, ": fondi ", r$row$funds, ", società ", r$row$issuers, ", legami confermati ", r$row$kept, " su ", r$row$pairs, ", famiglie ", r$row$families)
}

f <- last$f
W <- last$W
A <- last$A
fam <- last$fam
placebo <- if (RUNS > 0L && nrow(last$pairs)) na1_placebo(last$fit, f$fund, ALPHA, RUNS) else numeric(0)

# disposizione: ogni famiglia nel suo riquadro, così i legami tra famiglie restano leggibili; per ultimi i fondi
# senza legami confermati
g <- fam$g
cells <- c(sort(setdiff(unique(fam$family), 0L)), if (any(fam$family == 0L)) 0L)
lay <- xn_layout_cells(g, fam$family[V(g)$name], groups = cells, seed = 7L, wattr = if (ecount(g)) "weight" else NULL)
xy <- lay$xy[match(f$fund, V(g)$name), , drop = FALSE]

# il portafoglio di chi usa la pagina sulle stesse società
x <- setNames(rep(0, ncol(W)), colnames(W))
if (nrow(X)) {
  X <- X[issuer %in% colnames(W), .(x = sum(x)), by = issuer]
  x[X$issuer] <- X$x
}
has_x <- sum(x) > 0
on_me <- if (has_x && !is.null(last$press)) na1_pressure_on(x, W, A, last$sizes$size) else rep(NA_real_, nrow(f))
ov_me <- if (has_x) vapply(seq_len(nrow(W)), function(a) sum(pmin(W[a, ], x)), numeric(1)) else rep(NA_real_, nrow(f))

funds <- data.table(
  fund = f$fund, assets = f$assets, issuers = as.integer(rowSums(W > 0)), equity = rowSums(W),
  family = as.integer(fam$family[f$fund]), degree = fam$degree[f$fund], strength = fam$strength[f$fund], x = xy[, 1], y = xy[, 2],
  system = if (is.null(last$press)) NA_real_ else last$press$system[f$fund],
  exposed = if (is.null(last$press)) NA_real_ else last$press$exposed[f$fund],
  own = if (is.null(last$press)) NA_real_ else last$press$own[f$fund],
  covered = if (is.null(last$press)) NA_real_ else last$press$covered[f$fund],
  on_me = on_me, overlap_me = ov_me)

# le famiglie: fondi, patrimonio e le società più pesanti nel portafoglio che i fondi della famiglia formano insieme
families <- lapply(sort(setdiff(unique(funds$family), 0L)), function(k) {
  m <- funds[family == k][order(-assets)]
  held <- as.vector(crossprod(W[m$fund, , drop = FALSE], A[m$fund]))
  o <- order(-held)[seq_len(min(8L, sum(held > 0)))]
  list(family = k, funds = m$fund, assets = sum(m$assets), top = data.table(issuer = colnames(W)[o], share = held[o] / sum(held)))
})

crowd <- last$crowd
crowd[, size := if (is.null(last$sizes)) NA_real_ else last$sizes$size[issuer]]
crowd[, mine := x[issuer]]
setorder(crowd, -held, issuer)
keep_rows <- unique(c(seq_len(min(TOP_CROWD, nrow(crowd))), which(crowd$mine > 0)))
crowd_out <- crowd[sort(keep_rows)]

P <- last$pairs[order(-overlap, a, b)]
xn_write_json(list(
  facts = list(latest = latest, dates = length(dates), funds = nrow(f), issuers = ncol(W), pairs = nrow(P), kept = sum(P$keep), alpha = ALPHA,
               placebo_runs = length(placebo), placebo_mean = if (length(placebo)) mean(placebo) else NA_real_,
               placebo_max = if (length(placebo)) max(placebo) else NA_real_, families = max(funds$family),
               modularity = fam$modularity, base = spec$base, has_pressure = !is.null(last$press), has_portfolio = has_x,
               portfolio_matched = sum(x), sticks = if (is.null(last$sizes)) NULL else as.list(last$sizes$scale),
               cap = last$row$cap, dropped = as.list(last$dropped)),
  dates = unname(rows),
  funds = funds[order(-assets, fund)],
  pairs = P[, .(a, b, overlap, shared, expected, p, keep)],
  families = families,
  crowd = crowd_out[, .(issuer, funds, held, share, size, mine)],
  cells = data.table(family = cells, x = lay$captions[, 1], y = lay$captions[, 2])
), file.path(work, "study_r.json"))
xn_log("ultima data ", latest, ": ", nrow(f), " fondi, ", sum(P$keep), " legami confermati (con reti casuali: ",
       if (length(placebo)) round(mean(placebo), 2) else "non provato", "), ", max(funds$family), " famiglie")
