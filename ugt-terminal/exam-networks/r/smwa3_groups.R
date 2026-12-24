#!/usr/bin/env Rscript
# SMWA 3 - Chi annuncia insieme a chi: la rete dei gruppi Telegram che hanno annunciato gli stessi pump.
#
# Nodi      gruppi con almeno un pump di cui si conosce l'ora.
# Legami    non orientati: i due gruppi hanno annunciato lo stesso pump (stessa coppia sullo stesso exchange, entro dieci
#           minuti). Peso = pump in comune. Un legame è tenuto solo se i pump in comune sono più di quanti ne darebbe il
#           caso tra due gruppi con quella attività negli stessi giorni (prova ipergeometrica, Bonferroni sulle coppie).
# Ordine    per ogni legame, chi dei due ha scritto prima e con quale distacco.
# Ingresso  <lavoro>/members.csv scritto da tools/smwa3_build.py: event, exchange, day, group, t.
# Uscita    <lavoro>/groups_r.json: gruppi con misure, comunità e coordinate; legami; confronto con annunci scambiati a caso.
#
# Uso: Rscript smwa3_groups.R <cartella di lavoro>

source("lib.R")
source("smwa3_lib.R")

ALPHA <- 0.01     # livello della prova sui legami, prima della correzione
RUNS <- 20L       # prove con i gruppi scambiati a caso

args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 1L) stop("uso: Rscript smwa3_groups.R <cartella di lavoro>")
work <- args[1]
M <- fread(file.path(work, "members.csv"), encoding = "UTF-8", colClasses = list(character = c("exchange", "day", "group"), numeric = "t", integer = "event"))
if (!nrow(M)) stop("nessun annuncio con l'ora")

net <- smwa3_network(M, ALPHA)
G <- net$G
P <- net$P
g <- net$g
if (ecount(g)) E(g)$lw <- sqrt(E(g)$weight)
lay <- xn_layout_linked(g, size = G$pumps[match(V(g)$name, G$group)], seed = 7L, wattr = if (ecount(g)) "lw" else NULL)
G[, `:=`(x = lay$xy[match(group, V(g)$name), 1], y = lay$xy[match(group, V(g)$name), 2])]
shuffled <- smwa3_shuffled(M, ALPHA, RUNS)

K <- P[keep == TRUE][order(-shared)]
com <- G[community > 0L, .(groups = list(group[order(-pumps)]), size = .N, pumps = sum(pumps)), by = community][order(community)]
inside <- if (nrow(K)) sum(K$shared[G$community[match(K$a, G$group)] == G$community[match(K$b, G$group)]]) / sum(K$shared) else NA_real_
xn_write_json(list(
  facts = list(groups = nrow(G), events = uniqueN(M$event), crowded = uniqueN(M[, if (.N >= 2L) .SD, by = event]$event),
               pairs_tested = nrow(P), pairs_shared = sum(P$shared > 0L), kept = nrow(K), alpha = ALPHA,
               shuffled_runs = RUNS, shuffled_mean = mean(shuffled), shuffled_max = max(shuffled),
               linked = sum(G$degree > 0L), communities = nrow(com), modularity = net$modularity, weight_inside = inside,
               density = if (nrow(G) > 1L) nrow(K) / choose(nrow(G), 2) else NA_real_),
  groups = G[order(-pumps, group)],
  links = K[, .(a, b, shared, expected, p, a_first, b_first, lag, na, nb, N)],
  communities = com,
  lone = list(n = length(lay$lone), x = lay$caption[1], y = lay$caption[2])
), file.path(work, "groups_r.json"))
xn_log("gruppi: ", nrow(G), "; coppie provate: ", nrow(P), "; legami tenuti: ", nrow(K), " (con gruppi scambiati: ", round(mean(shuffled), 1), ")")
