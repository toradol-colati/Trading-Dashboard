#!/usr/bin/env Rscript
# NA 4 - Chi pubblica lo stesso testo di chi: la rete delle testate lette da GDELT (articoli in inglese e in italiano).
#
# Nodi      testate (un sito = una testata) e agenzie di stampa.
# Legami    A) agenzia -> testata, orientato: la testata ha pubblicato un testo dell'agenzia. Peso = numero di testi.
#           B) testata - testata, non orientato: le due testate hanno pubblicato lo stesso testo. Peso = numero di testi
#              in comune. Il legame è tenuto solo se supera la prova ipergeometrica di Tumminello et al. (2011),
#              fatta per classi di ampiezza del gruppo e corretta per il numero di confronti (Bonferroni).
# Ingresso  tabelle giornaliere scritte da xn/steps/na4_outlets.py: gruppi di copie, appartenenze, testate, citazioni
#           (dizionario dei dati in docs/na4.md).
# Uscita    <lavoro>/outlets_r.json: statistiche descrittive, misure di rete, comunità, confronti e coordinate delle figure.
#
# Uso: Rscript na4_outlets.R <cartella di lavoro>

source("lib.R")

ALPHA <- 0.01                       # livello della prova sui legami
CLASS_BREAKS <- c(2, 3, 5, 10, 30)  # classi di ampiezza del gruppo: 2 | 3-4 | 5-9 | 10-29 | 30 o più
CLASS_LABELS <- c("2", "3-4", "5-9", "10-29", "30+")
MIN_ARTICLES <- 20L                 # articoli nel periodo perché una testata entri nelle tabelle
N_NULL <- 10L                       # reti casuali per il confronto

args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 1L) stop("uso: Rscript na4_outlets.R <cartella di lavoro>")
work <- args[1]
days <- fromJSON(file.path(work, "outlets_days.json"))$days
if (length(days) < 1L) stop("nessuna giornata da analizzare")

read_days <- function(kind, cols) {
  rbindlist(lapply(days, function(d) {
    x <- xn_read_gz(file.path(work, "days", paste0(d, ".", kind, ".csv.gz")), cols)
    x[, day := d]
    x
  }), use.names = TRUE)
}
G <- read_days("groups", c(gid = "character", n_sites = "integer", wire = "character", fin = "integer", lang = "character",
                           start = "numeric", title = "character"))
M <- read_days("members", c(gid = "character", site = "character", t = "numeric", declared = "integer", signed = "character",
                            lag = "numeric", g_title = "integer", g_opening = "integer"))
S <- read_days("sites", c(site = "character", outlet = "character", articles = "integer", fin_articles = "integer",
                          in_groups = "integer", fin_in_groups = "integer"))
C <- read_days("cites", c(site = "character", brand = "character", n = "integer", n_fin = "integer"))
xn_log("letti ", length(days), " giorni: ", nrow(G), " gruppi, ", nrow(M), " appartenenze, ", uniqueN(S$site), " testate")

# ---------------------------------------------------------------------------------------------------------------
# Costruzione delle due reti da una tabella di appartenenze (gruppo, giorno, testata, firma d'agenzia).
# È una funzione perché la stessa costruzione viene ripetuta sulle varianti usate per la robustezza.
# ---------------------------------------------------------------------------------------------------------------
build <- function(Mv, seed = 1L, communities = TRUE) {
  Mv <- unique(Mv[, .(gid, day, site, signed)], by = c("gid", "site"))
  Mv[, n := .N, by = gid]
  Mv <- Mv[n >= 2L]
  if (nrow(Mv) == 0L) stop("nessun gruppo con almeno due testate")
  # firma del gruppo: l'agenzia più frequente tra le copie firmate
  lab <- unique(Mv[signed != "", .N, by = .(gid, signed)][order(gid, -N, signed)], by = "gid")[, .(gid, wire = signed)]
  Mv <- merge(Mv, lab, by = "gid", all.x = TRUE)
  Mv[is.na(wire), wire := ""]
  k <- Mv[, .(k = .N, k_wire = sum(wire != "")), by = site]
  wire_edges <- Mv[wire != "", .(stories = .N, signed = sum(signed == wire)), by = .(wire, site)]

  # proiezione testata-testata con prova ipergeometrica per classe di ampiezza
  lv <- sort(unique(Mv$site))
  Mv[, sid := match(site, lv)]
  Mv[, cls := findInterval(n, CLASS_BREAKS)]
  acc <- vector("list", uniqueN(Mv$day))
  i <- 0L
  for (d in unique(Mv$day)) {                       # un giorno alla volta: le coppie di un mese non stanno in memoria insieme
    x <- Mv[day == d, .(gid, cls, sid)]
    p <- x[x, on = "gid", allow.cartesian = TRUE][sid < i.sid, .(n = .N), by = .(cls, a = sid, b = i.sid)]
    i <- i + 1L
    acc[[i]] <- p
  }
  P <- rbindlist(acc)[, .(n = sum(n)), by = .(cls, a, b)]
  Nc <- Mv[, .(N = uniqueN(gid)), by = cls]
  kc <- Mv[, .(kc = .N), by = .(cls, sid)]
  P <- merge(P, Nc, by = "cls")
  P[kc, ka := i.kc, on = .(cls, a = sid)]
  P[kc, kb := i.kc, on = .(cls, b = sid)]
  # P(X >= n) con X ipergeometrica: n gruppi in comune tra ka e kb appartenenze su N gruppi della classe
  P[, p := phyper(n - 1, ka, N - ka, kb, lower.tail = FALSE)]
  n_tests <- choose(length(lv), 2) * nrow(Nc)
  thr_bonf <- ALPHA / n_tests
  ps <- sort(P$p)
  ok <- which(ps <= seq_along(ps) * ALPHA / n_tests)          # Benjamini-Hochberg sul totale dei confronti possibili
  thr_fdr <- if (length(ok)) ps[max(ok)] else 0
  V <- P[, .(n = sum(n), p = min(p)), by = .(a, b)]
  kt <- k$k[match(lv, k$site)]
  V[, jac := n / (kt[a] + kt[b] - n)]
  V[, `:=`(bonf = p < thr_bonf, fdr = p <= thr_fdr)]
  V[, `:=`(sa = lv[a], sb = lv[b])]

  out <- list(k = k, wire_edges = wire_edges, V = V, n_sites = length(lv), n_groups = uniqueN(Mv$gid), n_tests = n_tests,
              thr_bonf = thr_bonf, thr_fdr = thr_fdr, n_pairs = nrow(V), n_bonf = sum(V$bonf), n_fdr = sum(V$fdr),
              classes = merge(Nc, P[, .(pairs = .N, valid = sum(p < thr_bonf)), by = cls], by = "cls", all.x = TRUE)[order(cls)])
  if (communities) {
    E <- V[bonf == TRUE]
    g <- graph_from_data_frame(E[, .(sa, sb, n, jac)], directed = FALSE)
    set.seed(seed)
    cl <- cluster_louvain(g, weights = E(g)$jac)
    out$g <- g
    out$memb <- setNames(as.integer(membership(cl)), V(g)$name)
    out$modularity <- modularity(g, membership(cl), weights = E(g)$jac)
  }
  out
}

# Confronto di una variante con la rete di riferimento.
compare_builds <- function(A, B) {
  kk <- merge(A$k[, .(site, k)], B$k[, .(site, k)], by = "site")
  wa <- A$wire_edges[, .(out = uniqueN(site)), by = wire]
  wb <- B$wire_edges[, .(out = uniqueN(site)), by = wire]
  ww <- merge(wa, wb, by = "wire")
  ea <- A$V[bonf == TRUE, paste(sa, sb)]
  eb <- B$V[bonf == TRUE, paste(sa, sb)]
  top <- function(x) x$k[order(-k)][seq_len(min(100L, nrow(x$k)))]$site
  list(groups = B$n_groups, sites = B$n_sites, links = B$n_bonf,
       rho_sites = xn_spearman(kk$k.x, kk$k.y), rho_wires = xn_spearman(ww$out.x, ww$out.y),
       top100 = length(intersect(top(A), top(B))) / 100,
       links_kept = if (length(ea)) length(intersect(ea, eb)) / length(ea) else NA_real_,
       nmi = if (!is.null(B$memb)) xn_nmi(A$memb, B$memb) else NA_real_)
}

# ---------------------------------------------------------------------------------------------------------------
# 1. Rete di riferimento
# ---------------------------------------------------------------------------------------------------------------
B <- build(M)
xn_log("rete di riferimento: ", B$n_sites, " testate in gruppi, ", B$n_pairs, " coppie osservate, ", B$n_bonf, " legami validati")
g <- B$g
memb <- B$memb

sites <- S[, .(outlet = outlet[which.max(nchar(outlet))], articles = sum(articles), fin_articles = sum(fin_articles),
               in_groups = sum(in_groups), fin_in_groups = sum(fin_in_groups), days = .N), by = site]
sites[B$k, `:=`(k = i.k, k_wire = i.k_wire), on = "site"]
sites[is.na(k), `:=`(k = 0L, k_wire = 0L)]
sites[, comm := memb[site]]
sites[, copy_share := pmin(1, k / pmax(articles, 1L))]
sites[, wire_share := pmin(1, k_wire / pmax(articles, 1L))]

# ---------------------------------------------------------------------------------------------------------------
# 2. Statistiche descrittive
# ---------------------------------------------------------------------------------------------------------------
size_class <- G[, .(groups = .N, memberships = sum(n_sites)), by = .(cls = findInterval(n_sites, c(2, 3, 5, 10, 30, 100)))][order(cls)]
size_class[, label := c("2", "3-4", "5-9", "10-29", "30-99", "100+")[cls]]
by_day <- merge(S[, .(sites = .N, articles = sum(articles), in_groups = sum(in_groups)), by = day],
                G[, .(groups = .N, signed = sum(wire != ""), fin = sum(fin), it = sum(lang == "it")), by = day], by = "day")[order(day)]
desc <- list(
  days = days, n_days = length(days), sites = nrow(sites), sites_in_groups = B$n_sites,
  articles = sum(sites$articles), fin_articles = sum(sites$fin_articles),
  groups = nrow(G), memberships = nrow(M), groups_fin = sum(G$fin), groups_it = sum(G$lang == "it"),
  copy_share = sum(sites$in_groups) / sum(sites$articles),
  fin_copy_share = sum(sites$fin_in_groups) / max(1, sum(sites$fin_articles)),
  size_median = median(G$n_sites), size_p90 = as.numeric(quantile(G$n_sites, 0.9)), size_p99 = as.numeric(quantile(G$n_sites, 0.99)),
  size_max = max(G$n_sites), groups_signed = sum(G$wire != ""), memberships_signed = sum(M$signed != ""),
  declared_share = mean(M$declared), size_class = size_class[, .(label, groups, memberships)], by_day = by_day)

# ---------------------------------------------------------------------------------------------------------------
# 3. Rete A: agenzia -> testata (orientata, pesata)
# ---------------------------------------------------------------------------------------------------------------
WE <- B$wire_edges
gw <- graph_from_data_frame(WE[, .(from = paste0("w:", wire), to = site, weight = stories)], directed = TRUE)
V(gw)$wire <- startsWith(V(gw)$name, "w:")
hs <- hits_scores(gw, weights = E(gw)$weight)
wires <- WE[, .(outlets = uniqueN(site), stories_placed = sum(stories), signed = sum(signed)), by = wire]
wires[G[wire != "", .(groups = .N, fin = sum(fin), median_size = as.numeric(median(n_sites)), max_size = max(n_sites)), by = wire],
      `:=`(groups = i.groups, fin = i.fin, median_size = i.median_size, max_size = i.max_size), on = "wire"]
wires[, hub := hs$hub[match(paste0("w:", wire), V(gw)$name)]]
wires[, outlets_share := outlets / B$n_sites]
# quanto dipende una testata da un'agenzia sola: indice di Herfindahl delle sue fonti d'agenzia
dep <- WE[, .(wire_stories = sum(stories), wires_used = .N, hhi = sum((stories / sum(stories))^2), main_wire = wire[which.max(stories)]), by = site]
sites[dep, `:=`(wire_stories = i.wire_stories, wires_used = i.wires_used, hhi = i.hhi, main_wire = i.main_wire), on = "site"]
sites[, authority := hs$authority[match(site, V(gw)$name)]]
wire_net <- list(nodes = vcount(gw), wires = sum(V(gw)$wire), outlets = sum(!V(gw)$wire), edges = ecount(gw),
                 weight = sum(E(gw)$weight), reciprocity = 0,
                 outlets_multi = sum(degree(gw, mode = "in")[!V(gw)$wire] >= 2L))

# ---------------------------------------------------------------------------------------------------------------
# 4. Rete B: testate che pubblicano gli stessi testi (validata) - misure globali, centralità, comunità
# ---------------------------------------------------------------------------------------------------------------
comp <- components(g)
giant <- induced_subgraph(g, which(comp$membership == which.max(comp$csize)))
deg <- degree(g)
strn <- strength(g, weights = E(g)$n)
core <- coreness(g)
set.seed(1L)
pr <- page_rank(g, weights = E(g)$jac)$vector
btw <- if (ecount(g) <= 400000L) betweenness(g, directed = FALSE, weights = NA, cutoff = 4) else rep(NA_real_, vcount(g))
node <- data.table(site = V(g)$name, degree = deg, strength = strn, core = core, pagerank = pr, betweenness = btw, comm = memb[V(g)$name])
sites[node, `:=`(degree = i.degree, strength = i.strength, core = i.core, pagerank = i.pagerank, betweenness = i.betweenness), on = "site"]

glob <- function(h) list(nodes = vcount(h), edges = ecount(h), density = edge_density(h), mean_degree = mean(degree(h)),
                         transitivity = transitivity(h, type = "global"), assortativity = assortativity_degree(h),
                         components = components(h)$no, giant_share = max(components(h)$csize) / vcount(h))
net <- glob(g)
net$modularity <- B$modularity
net$communities <- length(unique(memb))
net$max_core <- max(core)
net$degree_median <- median(deg)
net$degree_p90 <- as.numeric(quantile(deg, 0.9))
net$degree_max <- max(deg)
net$mean_distance <- if (ecount(giant) <= 400000L) mean_distance(giant, directed = FALSE) else NA_real_
net$n_pairs <- B$n_pairs
net$n_fdr <- B$n_fdr
net$n_tests <- B$n_tests
net$thr_bonf <- B$thr_bonf
net$classes <- B$classes[, .(label = CLASS_LABELS[cls + 0L], groups = N, pairs, valid)]

# confronto con reti casuali con gli stessi gradi (scambio di estremi): transitività e modularità attese
xn_log("confronto con ", N_NULL, " reti casuali")
null_stats <- rbindlist(lapply(seq_len(N_NULL), function(r) {
  set.seed(100L + r)
  h <- rewire(g, keeping_degseq(niter = 5L * ecount(g)))
  cl <- cluster_louvain(h)
  data.table(transitivity = transitivity(h, type = "global"), modularity = modularity(cl))
}))
set.seed(1L)
mod_unweighted <- modularity(cluster_louvain(g, weights = NA))
zs <- function(obs, x) if (sd(x) > 0) (obs - mean(x)) / sd(x) else NA_real_
net$null <- list(n = N_NULL, transitivity_mean = mean(null_stats$transitivity), transitivity_sd = sd(null_stats$transitivity),
                 transitivity_z = zs(net$transitivity, null_stats$transitivity),
                 modularity_obs = mod_unweighted, modularity_mean = mean(null_stats$modularity), modularity_sd = sd(null_stats$modularity),
                 modularity_z = zs(mod_unweighted, null_stats$modularity))

# comunità: nome dal dominio comune, altrimenti dalle testate più collegate
node[, base := xn_base_domain(site)]
node[sites, `:=`(outlet = i.outlet, articles = i.articles, k = i.k, main_wire = i.main_wire), on = "site"]
node[is.na(outlet), outlet := ""]                  # testata vista solo nelle ore del giorno dopo: nessun articolo contato nel periodo
CM <- node[, {
  o <- order(-strength)
  tb <- sort(table(base), decreasing = TRUE)
  mw <- main_wire[!is.na(main_wire)]
  list(size = .N, strength = sum(strength), articles = sum(articles, na.rm = TRUE), groups = sum(k, na.rm = TRUE),
       domain = names(tb)[1], domain_share = as.numeric(tb[1]) / .N,
       first = ifelse(outlet[o[1]] != "", outlet[o[1]], site[o[1]]),
       top = paste(head(ifelse(outlet[o] != "", outlet[o], site[o]), 4L), collapse = " · "),
       top_sites = paste(head(site[o], 4L), collapse = " · "),
       main_wire = if (length(mw) >= .N / 2) names(sort(table(mw), decreasing = TRUE))[1] else "")
}, by = comm][order(-size)]
CM[, name := ifelse(domain_share >= 0.5 & size >= 3L, domain, first)]
# due comunità con lo stesso nome (più reti dentro lo stesso dominio) sono numerate dalla più grande
CM[, `:=`(dup = .N, rk = seq_len(.N)), by = name]
CM[dup > 1L, name := paste(name, rk)]
CM[, `:=`(dup = NULL, rk = NULL)]
# quanto dei legami di una comunità resta al suo interno
el <- as_data_frame(g, what = "edges")
setDT(el)
el[, `:=`(ca = memb[from], cb = memb[to])]
inside <- el[, .(w = sum(n)), by = .(comm = ca, same = ca == cb)]
inside2 <- rbind(inside, el[ca != cb, .(w = sum(n), same = FALSE), by = .(comm = cb)])[, .(inside = sum(w[same]) / sum(w)), by = comm]
CM[inside2, inside := i.inside, on = "comm"]

# robustezza delle comunità all'algoritmo
set.seed(1L)
alt_infomap <- tryCatch(membership(cluster_infomap(g, e.weights = E(g)$jac, nb.trials = 3)), error = function(e) NULL)
set.seed(1L)
alt_lp <- tryCatch(membership(cluster_label_prop(g, weights = E(g)$jac)), error = function(e) NULL)
alg <- list(louvain = length(unique(memb)),
            infomap = if (is.null(alt_infomap)) NA else length(unique(alt_infomap)),
            infomap_nmi = if (is.null(alt_infomap)) NA_real_ else compare(memb, as.integer(alt_infomap), method = "nmi"),
            label_prop = if (is.null(alt_lp)) NA else length(unique(alt_lp)),
            label_prop_nmi = if (is.null(alt_lp)) NA_real_ else compare(memb, as.integer(alt_lp), method = "nmi"))

# ---------------------------------------------------------------------------------------------------------------
# 5. Voci indipendenti: quante comunità diverse pubblicano un testo (una testata fuori dalla rete conta per sé)
# ---------------------------------------------------------------------------------------------------------------
M[, voice := ifelse(is.na(memb[site]), site, paste0("c", memb[site]))]
vo <- M[, .(sites = .N, voices = uniqueN(voice)), by = gid]
G[vo, voices := i.voices, on = "gid"]
voices <- list(
  total_sites = sum(G$n_sites), total_voices = sum(G$voices),
  median_sites_5 = median(G[n_sites >= 5L]$n_sites), median_voices_5 = median(G[n_sites >= 5L]$voices),
  one_voice_share_5 = mean(G[n_sites >= 5L]$voices == 1L),
  fin_total_sites = sum(G[fin == 1L]$n_sites), fin_total_voices = sum(G[fin == 1L]$voices))
story_cols <- c("gid", "day", "title", "wire", "lang", "fin", "n_sites", "voices")
stories <- unique(rbind(G[order(-n_sites)][seq_len(min(.N, 60L)), ..story_cols],
                        G[order(-voices)][seq_len(min(.N, 60L)), ..story_cols],
                        G[fin == 1L][order(-voices)][seq_len(min(.N, 60L)), ..story_cols]), by = "gid")

# ---------------------------------------------------------------------------------------------------------------
# 6. Chi arriva prima: solo dove la pagina dichiara l'ora, e solo se l'ordine di lettura di GDELT non la smentisce
# ---------------------------------------------------------------------------------------------------------------
D <- M[declared == 1L, .(gid, site, t, lag)]
D[, m := .N, by = gid]
D <- D[m >= 2L]
setorder(D, gid, t)
D[, `:=`(rk = seq_len(.N), gap = shift(t, type = "lead") - t), by = gid]
D[, minlag := min(lag), by = gid]
D[, first := rk == 1L & !is.na(gap) & gap >= 1 / 60 & lag <= minlag + 0.26]
lead <- D[, .(timed = .N, first = sum(first), expected = sum(1 / m), v = sum((1 / m) * (1 - 1 / m))), by = site]
lead[, z := ifelse(v > 0, (first - expected) / sqrt(v), NA_real_)]
sites[lead, `:=`(timed = i.timed, first = i.first, first_expected = i.expected, lead_z = i.z), on = "site"]
lead_info <- list(groups = uniqueN(D$gid), memberships = nrow(D), with_leader = sum(D$first))

# ---------------------------------------------------------------------------------------------------------------
# 7. Citazioni: quante testate citano un marchio come fonte
# ---------------------------------------------------------------------------------------------------------------
cites <- C[, .(sites = uniqueN(site), cites = sum(n), cites_fin = sum(n_fin), days = uniqueN(day)), by = brand][order(-sites)]
top_citers <- C[, .(n = sum(n)), by = .(brand, site)][order(brand, -n)][, .(top = paste(head(site, 4L), collapse = " · ")), by = brand]
cites[top_citers, top := i.top, on = "brand"]

# ---------------------------------------------------------------------------------------------------------------
# 8. Robustezza: regola di riconoscimento, finestra di tempo, soglia della prova, metà del periodo, modello nullo
# ---------------------------------------------------------------------------------------------------------------
xn_log("robustezza")
variants <- list()
add_variant <- function(id, label, Mv) {
  r <- tryCatch(compare_builds(B, build(Mv)), error = function(e) NULL)
  if (!is.null(r)) variants[[length(variants) + 1L]] <<- c(list(id = id, label = label), r)
}
add_variant("title", "solo titolo uguale", M[!is.na(g_title), .(gid = paste0(day, "t", g_title), day, site, signed)])
add_variant("opening", "solo attacco uguale", M[!is.na(g_opening), .(gid = paste0(day, "o", g_opening), day, site, signed)])
add_variant("w6", "copie entro 6 ore", M[lag <= 6])
add_variant("w12", "copie entro 12 ore", M[lag <= 12])
add_variant("w24", "copie entro 24 ore", M[lag <= 24])
add_variant("nowire", "senza i testi d'agenzia", M[gid %in% G[wire == ""]$gid])
if (length(days) >= 4L) {
  h <- days[seq_len(floor(length(days) / 2))]
  H1 <- build(M[day %in% h])
  H2 <- build(M[!(day %in% h)])
  variants[[length(variants) + 1L]] <- c(list(id = "halves", label = "prima metà contro seconda metà del periodo"), compare_builds(H1, H2))
}
# soglia meno severa (FDR al posto di Bonferroni): stesse coppie, più legami
gf <- graph_from_data_frame(B$V[fdr == TRUE, .(sa, sb, n, jac)], directed = FALSE)
set.seed(1L)
mf <- cluster_louvain(gf, weights = E(gf)$jac)
fdr_cmp <- list(links = ecount(gf), nodes = vcount(gf), communities = length(unique(membership(mf))),
                nmi = xn_nmi(memb, setNames(as.integer(membership(mf)), V(gf)$name)))
# modello nullo: le appartenenze sono rimescolate tra i gruppi dello stesso giorno (stesse ampiezze dei gruppi,
# stesso numero di gruppi per testata): quanti legami supererebbero la prova per caso
set.seed(7L)
Mn <- M[, .(gid = sample(gid), site, signed), by = day]
N0 <- build(Mn, communities = FALSE)
null_links <- list(pairs = N0$n_pairs, links = N0$n_bonf, links_fdr = N0$n_fdr)

# ---------------------------------------------------------------------------------------------------------------
# 9. Figure (coordinate; il disegno è nella pagina)
# ---------------------------------------------------------------------------------------------------------------
# Figura 1: agenzie e testate che ne pubblicano i testi
# (agenzie con almeno 20 testate; per ciascuna le 10 testate più servite, più le testate servite da almeno 5 agenzie)
big_wires <- wires[outlets >= 20L]$wire
keep <- unique(WE[wire %in% big_wires][order(wire, -stories)][, head(.SD, 10L), by = wire][stories >= 2L]$site)
keep <- union(keep, WE[wire %in% big_wires, .(w = .N), by = site][w >= 5L]$site)
E1 <- WE[wire %in% big_wires & site %in% keep, .(hub = paste0("w:", wire), leaf = site, w = stories)]
wl <- sort(unique(WE$wire))
if (nrow(E1)) {
  xy1 <- xn_layout_hubs(E1, seed = 4L)
  main1 <- E1[order(leaf, -w)][, .(main = sub("^w:", "", hub[1L]), s = sum(w), k = .N), by = leaf]
  hub1 <- E1[, .(s = sum(w)), by = hub]
  fig1_nodes <- copy(xy1)
  fig1_nodes[, wire := startsWith(id, "w:")]
  fig1_nodes[main1, `:=`(main = i.main, s = as.numeric(i.s), k = i.k), on = c(id = "leaf")]
  fig1_nodes[hub1, `:=`(main = sub("^w:", "", i.hub), s = as.numeric(i.s)), on = c(id = "hub")]
  fig1_nodes[wires, outlets := i.outlets, on = c(main = "wire")]
  fig1_nodes[, `:=`(group = match(main, wl) - 1L, label = ifelse(wire, sub("^w:", "", id), id))]
  fig1_nodes[sites, outlet := i.outlet, on = c(id = "site")]
  fig1_nodes[is.na(outlet), outlet := ""]
  fig1 <- list(nodes = fig1_nodes[, .(id, label, x, y, wire, s, k, outlets, group, outlet)],
               edges = E1[, .(s = hub, t = leaf, w)], wires = wl)
} else {
  fig1 <- list(nodes = list(), edges = list(), wires = wl)
}

# Figura 2: una comunità = un nodo; legame = testi in comune tra testate di comunità diverse (solo legami validati).
# Sono disegnate le comunità di almeno tre testate che hanno almeno un legame con un'altra.
big <- CM[size >= 3L]$comm
cg <- el[ca != cb & ca %in% big & cb %in% big, .(w = sum(n), links = .N), by = .(a = pmin(ca, cb), b = pmax(ca, cb))]
linked <- sort(unique(c(cg$a, cg$b)))
if (length(linked) >= 2L) {
  g2 <- graph_from_data_frame(cg[, .(a, b, weight = w)], directed = FALSE, vertices = data.frame(name = as.character(linked)))
  xy2 <- xn_layout(g2, seed = 5L, weights = NA)
  fig2_nodes <- data.table(id = paste0("c", linked), comm = linked, x = xy2[, 1], y = xy2[, 2])
  fig2_nodes[CM, `:=`(label = i.name, size = i.size, top = i.top), on = "comm"]
  fig2 <- list(nodes = fig2_nodes, edges = cg[, .(s = paste0("c", a), t = paste0("c", b), w, links)],
               n_big = length(big), n_alone = length(big) - length(linked))
} else {
  fig2 <- list(nodes = list(), edges = list(), n_big = length(big), n_alone = length(big) - length(linked))
}

# Figura 3: le comunità più grandi viste dall'interno (le 12 testate più collegate di ciascuna), una per riquadro
top_comm <- head(CM$comm, 10L)
pick <- node[comm %in% top_comm][order(comm, -strength)][, head(.SD, 12L), by = comm]$site
g3 <- induced_subgraph(g, which(V(g)$name %in% pick))
e3 <- as_data_frame(g3, what = "edges")
setDT(e3)
e3[, `:=`(ca = memb[from], cb = memb[to])]
# dentro un gruppo i legami sono quasi tutti presenti: bastano i più forti di ogni testata; tra gruppi restano tutti
e3in <- e3[ca == cb][order(-jac)]
e3in[, r1 := seq_len(.N), by = from]
e3in[, r2 := seq_len(.N), by = to]
e3 <- rbind(e3in[r1 <= 4L | r2 <= 4L, .(from, to, n, jac, ca, cb)], e3[ca != cb][order(-jac)][seq_len(min(.N, 150L))])
g3 <- graph_from_data_frame(e3[, .(from, to, n, jac)], directed = FALSE, vertices = data.frame(name = V(g3)$name))
l3 <- xn_layout_cells(g3, memb[V(g3)$name], groups = top_comm, ncol = 5L, seed = 6L, wattr = "jac")
fig3_nodes <- data.table(id = V(g3)$name, x = l3$xy[, 1], y = l3$xy[, 2], comm = memb[V(g3)$name])
fig3_nodes[node, s := i.strength, on = c(id = "site")]
fig3_nodes[sites, outlet := i.outlet, on = c(id = "site")]
fig3_nodes[is.na(outlet), outlet := ""]
fig3_nodes[, group := match(comm, top_comm) - 1L]
fig3 <- list(nodes = fig3_nodes, edges = e3[, .(s = from, t = to, w = jac, inside = ca == cb)],
             legend = CM[match(top_comm, CM$comm), .(comm, name, size)],
             captions = data.table(x = l3$captions[, 1], y = l3$captions[, 2], group = seq_along(top_comm) - 1L))

# ---------------------------------------------------------------------------------------------------------------
# 10. Tabelle e uscita
# ---------------------------------------------------------------------------------------------------------------
outlets <- sites[articles >= MIN_ARTICLES][order(-articles)]
outlets[CM, `:=`(comm_name = i.name, comm_size = i.size), on = "comm"]
res <- list(
  generated = format(Sys.time(), "%Y-%m-%dT%H:%M:%SZ", tz = "UTC"),
  params = list(alpha = ALPHA, classes = CLASS_LABELS, min_articles = MIN_ARTICLES, n_null = N_NULL),
  desc = desc, wires = wires[order(-outlets)], wire_net = wire_net, net = net, communities = CM, algorithms = alg,
  voices = voices, stories = stories, lead = lead_info, cites = cites,
  outlets = outlets[seq_len(min(.N, 500L))], n_outlets = nrow(outlets),
  variants = variants, fdr = fdr_cmp, null_links = null_links,
  fig1 = fig1, fig2 = fig2, fig3 = fig3)
xn_write_json(res, file.path(work, "outlets_r.json"))
# il gruppo di ogni testata, per chi vuole guardarlo fuori dalla pagina: compare solo quando è completo
comm_file <- file.path(work, "communities.csv")
fwrite(node[, .(site, comm)], paste0(comm_file, ".tmp"))
if (!file.rename(paste0(comm_file, ".tmp"), comm_file)) stop("impossibile scrivere ", comm_file)
xn_log("fatto: ", nrow(CM), " comunità, modularità ", round(B$modularity, 3))
