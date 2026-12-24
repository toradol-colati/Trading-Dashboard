#!/usr/bin/env Rscript
# NA 3 - Cosa crolla se cade una stablecoin: la rete tra protocolli e token letta da DefiLlama.
#
# Nodi      protocolli (i più grandi per valore, senza le borse centralizzate) e token.
# Legami    A) protocollo - token: il protocollo tiene il token. Peso: dollari tenuti (quota del valore del
#              protocollo quando serve confrontare protocolli di taglia diversa).
#           B) protocollo -> token: il token è un diritto sul valore del protocollo, come quota (share) o come debito
#              garantito (debt).
#           C) token -> token: il secondo si crea consegnando il primo alla pari, e non può valere di più.
#           Letti nel verso in cui passa una perdita, A va dal token al protocollo che lo tiene.
# Ingresso  tabelle scritte da xn/na3.py: protocols, holdings, claims, par, tokens (dizionario in docs/na3.md).
# Uscita    map        <lavoro>/map_r.json: statistiche, centralità, comunità, confronto con un modello nullo,
#                      robustezza, tabella del danno, coordinate della figura
#           scenarios  per ogni scenario dell'elenco, valori dei token e perdite dei protocolli
#
# Uso: Rscript na3_contagion.R <cartella delle tabelle> map
#      Rscript na3_contagion.R <cartella delle tabelle> scenarios [elenco.json [risultati.json]]
#      (senza nomi: scenarios.json e scenarios_r.json nella cartella delle tabelle)
#
# Elenco degli scenari: {"tokens": [...], "losses": [...]} per un token alla volta a ogni perdita, "custom":
# [{"id", "shocks": {token: perdita}, "rules": [{"rule", "par"}]}] per i casi con più token o altre regole,
# "min_share" e "min_usd": un protocollo è elencato se perde almeno quella quota del suo valore o quei dollari.

source("lib.R")
source("na3_lib.R")

LOSS <- 0.25            # perdita di riferimento della tabella del danno
THRESHOLD <- 0.05       # un protocollo "colpito" perde almeno questa quota del suo valore
MIN_STRESS <- 1e6       # dollari tenuti perché un token entri nella tabella del danno
N_NULL <- 100L          # reti rimescolate per il confronto (con 20 lo scarto tipo, e quindi z, cambiava del 50% tra due reti quasi uguali)
MAP_TOKENS <- 30L       # token nella figura
MAP_SHARE <- 0.20       # un legame entra nella figura se pesa almeno questa quota del valore del protocollo...
MAP_USD <- 2e8          # ...o almeno questi dollari

args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 2L || !(args[2] %in% c("map", "scenarios"))) stop("uso: Rscript na3_contagion.R <cartella delle tabelle> map|scenarios [elenco [risultati]]")
work <- args[1]
mode <- args[2]
net <- na3_read(work)
xn_log("rete: ", nrow(net$P), " protocolli, ", length(net$tokens), " token, ", sum(net$H > 0), " posizioni, ", nrow(net$claims),
       " diritti, ", nrow(net$par), " creazioni alla pari")

# ---------------------------------------------------------------------------------------------------------------
# scenari
# ---------------------------------------------------------------------------------------------------------------
run_scenario <- function(net, shocks, rules, min_share = 0, min_usd = 0) {
  counted <- net$P$bridge == 0L
  lapply(rules, function(ru) {
    r <- na3_clear(net, shocks, ru$rule, isTRUE(ru$par))
    hit <- which(r$x < 1 - 1e-9)
    pr <- r$protocols
    show <- which(pr$loss > 0 & (pr$share >= min_share | pr$loss >= min_usd))
    show <- show[order(-pr$loss[show])]
    list(rule = ru$rule, par = isTRUE(ru$par), converged = r$converged, iterations = r$iterations, unpaid = r$unpaid,
         direct = sum(pr$direct[counted]), indirect = sum(pr$indirect[counted]), total = sum(pr$loss[counted]),
         bridged = sum(pr$loss[!counted]), protocols_hit = sum(pr$loss[counted] > 0), protocols_over = sum(pr$share[counted] >= THRESHOLD),
         tokens = data.table(token = net$tokens[hit], value = r$x[hit], round = r$round[hit]),
         protocols = data.table(protocol = pr$protocol[show], before = pr$before[show], loss = pr$loss[show], direct = pr$direct[show],
                                share = pr$share[show], round = pr$round[show]))
  })
}

if (mode == "scenarios") {
  spec_file <- if (length(args) >= 3L) args[3] else file.path(work, "scenarios.json")
  out_file <- if (length(args) >= 4L) args[4] else file.path(work, "scenarios_r.json")
  spec <- fromJSON(spec_file, simplifyVector = FALSE)
  min_share <- if (is.null(spec$min_share)) 0 else spec$min_share
  min_usd <- if (is.null(spec$min_usd)) 0 else spec$min_usd
  rules_main <- list(list(rule = "clearing", par = TRUE), list(rule = "debtrank", par = TRUE))
  res <- list()
  skipped <- character(0)
  for (tk in unlist(spec$tokens)) {
    if (!(tk %in% net$tokens)) { skipped <- c(skipped, tk); next }
    for (L in unlist(spec$losses)) {
      res[[length(res) + 1L]] <- list(id = paste0(tk, "@", L), token = tk, loss = L,
                                      results = run_scenario(net, setNames(L, tk), rules_main, min_share, min_usd))
    }
  }
  for (cu in spec$custom) {
    shocks <- unlist(cu$shocks)
    unknown <- setdiff(names(shocks), net$tokens)
    if (length(unknown)) { skipped <- c(skipped, paste0(cu$id, ": ", paste(unknown, collapse = ", "))); next }
    rules <- if (length(cu$rules)) cu$rules else rules_main
    res[[length(res) + 1L]] <- list(id = cu$id, shocks = as.list(shocks), results = run_scenario(net, shocks, rules, min_share, min_usd))
  }
  xn_write_json(list(scenarios = res, skipped = as.list(skipped), threshold = THRESHOLD), out_file)
  xn_log("scenari calcolati: ", length(res), if (length(skipped)) paste0(" (saltati: ", length(skipped), ")") else "")
  quit(status = 0)
}

# ---------------------------------------------------------------------------------------------------------------
# mappa: statistiche descrittive
# ---------------------------------------------------------------------------------------------------------------
H <- net$H
P <- net$P
tvl <- setNames(P$tvl, P$protocol)
idx <- which(H > 0, arr.ind = TRUE)
h <- data.table(protocol = P$protocol[idx[, 1]], token = net$tokens[idx[, 2]], usd = H[idx])
deg_p <- rowSums(H > 0)
deg_t <- colSums(H > 0)
held <- colSums(H)
hhi <- function(v) { s <- v / sum(v); sum(s^2) }
conc_p <- h[, .(hhi = hhi(usd), top = max(usd) / sum(usd)), by = protocol]
conc_t <- h[, .(hhi = hhi(usd), top = max(usd) / sum(usd)), by = token]
stable <- net$info$stable == 1L
stable[is.na(stable)] <- FALSE
by_cat <- merge(P[, .(protocol, category, tvl)], h[, .(in_stable = sum(usd[token %in% net$tokens[stable]]), in_tokens = sum(usd)), by = protocol],
                by = "protocol", all.x = TRUE)
by_cat[is.na(in_tokens), `:=`(in_tokens = 0, in_stable = 0)]
by_cat <- by_cat[, .(protocols = .N, value = sum(tvl), in_tokens = sum(in_tokens), in_stable = sum(in_stable)), by = category][order(-value)]
desc <- list(
  protocols = nrow(P), protocols_with_holdings = sum(deg_p > 0), tokens = sum(deg_t > 0), links = nrow(h),
  density = nrow(h) / (sum(deg_p > 0) * sum(deg_t > 0)), value = sum(P$tvl), in_tokens = sum(H), other = sum(P$other),
  deg_p = list(mean = mean(deg_p[deg_p > 0]), median = median(deg_p[deg_p > 0]), max = max(deg_p)),
  deg_t = list(mean = mean(deg_t[deg_t > 0]), median = median(deg_t[deg_t > 0]), max = max(deg_t), single = mean(deg_t[deg_t > 0] == 1)),
  conc_p = list(hhi_median = median(conc_p$hhi), top_median = median(conc_p$top), one_token = mean(conc_p$top >= 0.9)),
  conc_t = list(hhi_median = median(conc_t$hhi), top_median = median(conc_t$top)),
  top10_tokens = sum(sort(held, decreasing = TRUE)[1:min(10, length(held))]) / sum(held),
  stable_share = sum(held[stable]) / sum(held),
  by_category = by_cat)

# ---------------------------------------------------------------------------------------------------------------
# grafo delle dipendenze, centralità, catene circolari
# ---------------------------------------------------------------------------------------------------------------
g <- na3_graph(net)
gr <- reverse_edges(g)                       # dal dipendente a ciò da cui dipende: l'importanza risale verso l'origine del rischio
pr <- page_rank(gr, weights = E(gr)$weight)$vector
btw <- betweenness(g, directed = TRUE, weights = NA)
reach_out <- vapply(V(g)$name, function(v) length(subcomponent(g, v, mode = "out")) - 1L, integer(1))
reach_in <- vapply(V(g)$name, function(v) length(subcomponent(g, v, mode = "in")) - 1L, integer(1))
comp <- components(g, mode = "strong")
cyc <- which(comp$csize > 1L)
cycles <- lapply(cyc, function(k) {
  v <- V(g)$name[comp$membership == k]
  list(nodes = sub("^[pt]:", "", v), kinds = substr(v, 1, 1), n = length(v), protocols = sum(startsWith(v, "p:")),
       value = sum(V(g)$value[match(v[startsWith(v, "p:")], V(g)$name)]))
})
tok_names <- paste0("t:", net$tokens)
shares <- H / pmax(P$tvl, 1)
central_t <- data.table(token = net$tokens, holders = deg_t, held = held, share_sum = colSums(shares), pagerank = pr[tok_names],
                        betweenness = btw[tok_names], reach = reach_out[tok_names])
pro_names <- paste0("p:", P$protocol)
central_p <- data.table(protocol = P$protocol, tokens = deg_p, value = P$tvl, pagerank = pr[pro_names], betweenness = btw[pro_names],
                        exposed_to = reach_in[pro_names], reaches = reach_out[pro_names])

# ---------------------------------------------------------------------------------------------------------------
# tabella del danno e confronto tra centralità e danno simulato
# ---------------------------------------------------------------------------------------------------------------
cand <- net$tokens[held >= MIN_STRESS]
st <- na3_stress(net, cand, LOSS, "clearing", TRUE, THRESHOLD)
st_dr <- na3_stress(net, cand, LOSS, "debtrank", TRUE, THRESHOLD)
st[, `:=`(total_debtrank = st_dr$total, tokens_hit_debtrank = st_dr$tokens_hit)]
st[, amplification := ifelse(direct > 0, total / direct, NA_real_)]
st <- merge(st, central_t, by = "token")
measures <- c(holders = "holders", held = "held", share_sum = "share_sum", pagerank = "pagerank", betweenness = "betweenness", reach = "reach")
second <- st$indirect >= 1000              # token con un secondo giro: solo tra questi ha senso ordinare le perdite indirette
rho <- lapply(names(measures), function(m) list(measure = m, rho_total = xn_spearman(st[[m]], st$total),
                                                rho_indirect = xn_spearman(st[[m]][second], st$indirect[second]),
                                                rho_over = xn_spearman(st[[m]], st$protocols_over), n = nrow(st), n_second = sum(second)))
# colpi mirati: il token scelto per ciascun criterio, contro la media di un token preso a caso
pick <- function(col) st[order(-get(col), token)][1]
targeted <- rbindlist(list(
  data.table(target = "a caso (media)", token = NA_character_, total = mean(st$total), indirect = mean(st$indirect), protocols_over = mean(st$protocols_over), unpaid = mean(st$unpaid)),
  cbind(target = "più diffuso (numero di protocolli)", pick("holders")[, .(token, total, indirect, protocols_over, unpaid)]),
  cbind(target = "più tenuto (dollari)", pick("held")[, .(token, total, indirect, protocols_over, unpaid)]),
  cbind(target = "più centrale (PageRank)", pick("pagerank")[, .(token, total, indirect, protocols_over, unpaid)]),
  cbind(target = "più dannoso per numero di protocolli colpiti", pick("protocols_over")[, .(token, total, indirect, protocols_over, unpaid)]),
  cbind(target = "più dannoso al secondo giro", pick("indirect")[, .(token, total, indirect, protocols_over, unpaid)])), use.names = TRUE)
st[, `:=`(rank_held = frank(-held, ties.method = "min"), rank_over = frank(-protocols_over, ties.method = "min"),
          rank_indirect = frank(-indirect, ties.method = "min"), rank_holders = frank(-holders, ties.method = "min"))]

# ---------------------------------------------------------------------------------------------------------------
# comunità, somiglianza dei portafogli, modello nullo
# ---------------------------------------------------------------------------------------------------------------
co <- na3_communities(h, tvl, seed = 1L)
memb <- co$membership
C <- na3_overlap(H, P$tvl)
overlap_stats <- function(C) list(mean = mean(C, na.rm = TRUE), over_half = mean(C >= 0.5, na.rm = TRUE), over_09 = mean(C >= 0.9, na.rm = TRUE))
obs_overlap <- overlap_stats(C)
null <- rbindlist(lapply(seq_len(N_NULL), function(k) {
  hs <- na3_shuffle(h, swaps = 10L, seed = 100L + k)
  Hs <- matrix(0, nrow(P), length(net$tokens), dimnames = dimnames(H))
  Hs[cbind(match(hs$protocol, P$protocol), match(hs$token, net$tokens))] <- hs$usd
  o <- overlap_stats(na3_overlap(Hs, P$tvl))
  data.table(modularity = na3_communities(hs, tvl, seed = 1L)$modularity, overlap = o$mean, over_half = o$over_half)
}))
z <- function(x, v) if (sd(v) > 0) (x - mean(v)) / sd(v) else NA_real_
cat_of <- setNames(P$category, paste0("p:", P$protocol))
mp <- memb[names(memb) %in% names(cat_of)]
comm_tab <- rbindlist(lapply(sort(unique(memb)), function(k) {
  v <- names(memb)[memb == k]
  ps <- sub("^p:", "", v[startsWith(v, "p:")])
  ts <- sub("^t:", "", v[startsWith(v, "t:")])
  w <- h[protocol %in% ps & token %in% ts, .(usd = sum(usd)), by = token][order(-usd)]
  cats <- sort(table(P$category[P$protocol %in% ps]), decreasing = TRUE)
  data.table(community = k, protocols = length(ps), tokens = length(ts), value = sum(P$tvl[P$protocol %in% ps]),
             top_tokens = paste(head(w$token, 5), collapse = ", "),
             top_protocols = paste(head(P[protocol %in% ps][order(-tvl)]$name, 5), collapse = ", "),
             top_category = if (length(cats)) names(cats)[1] else "", top_category_share = if (length(cats)) cats[[1]] / length(ps) else NA_real_)
}))[order(-value)]
communities <- list(n = length(unique(memb)), modularity = co$modularity, table = comm_tab,
                    nmi_category = xn_nmi(setNames(as.character(mp), names(mp)), cat_of[names(mp)]),
                    null = list(runs = N_NULL, modularity_mean = mean(null$modularity), modularity_sd = sd(null$modularity), modularity_z = z(co$modularity, null$modularity),
                                overlap_mean = mean(null$overlap), overlap_z = z(obs_overlap$mean, null$overlap),
                                over_half_mean = mean(null$over_half), over_half_z = z(obs_overlap$over_half, null$over_half)),
                    overlap = obs_overlap)
pairs <- which(upper.tri(C) & !is.na(C) & C >= 0.9, arr.ind = TRUE)
keepP <- P$protocol[rowSums(H) > 0]
top_pairs <- data.table(a = keepP[pairs[, 1]], b = keepP[pairs[, 2]], cosine = C[pairs])
top_pairs[, size := pmin(tvl[a], tvl[b])]
top_pairs <- top_pairs[order(-size)][1:min(.N, 25L)]

# ---------------------------------------------------------------------------------------------------------------
# robustezza: la classifica del danno cambia se cambia la rete?
# ---------------------------------------------------------------------------------------------------------------
ord <- P[order(-tvl)]$protocol
variants <- list(
  list(id = "top200", label = "solo i 200 protocolli più grandi", net = na3_variant(net, protocols = head(ord, 200L))),
  list(id = "top100", label = "solo i 100 protocolli più grandi", net = na3_variant(net, protocols = head(ord, 100L))),
  list(id = "min1m", label = "solo le posizioni da almeno un milione di dollari", net = na3_variant(net, min_usd = 1e6)),
  list(id = "nobridge", label = "senza i ponti", net = na3_variant(net, bridges = FALSE)),
  list(id = "nopar", label = "senza la creazione alla pari", net = net, par = FALSE),
  list(id = "debtrank", label = "debito valutato alla DebtRank", net = net, rule = "debtrank"),
  list(id = "prorata", label = "debito valutato come una quota", net = net, rule = "prorata"))
top10 <- st[order(-total, token)][1:min(10L, .N)]$token
robust <- rbindlist(lapply(variants, function(v) {
  common <- intersect(cand, v$net$tokens[colSums(v$net$H) > 0])
  sv <- na3_stress(v$net, common, LOSS, if (is.null(v$rule)) "clearing" else v$rule, if (is.null(v$par)) TRUE else v$par, THRESHOLD)
  base <- st[match(common, token)]
  sec <- base$indirect >= 1000
  data.table(id = v$id, label = v$label, tokens = length(common), protocols = nrow(v$net$P), tokens_second = sum(sec),
             rho_total = xn_spearman(sv$total, base$total), rho_indirect = xn_spearman(sv$indirect[sec], base$indirect[sec]),
             rho_over = xn_spearman(sv$protocols_over, base$protocols_over),
             top10_kept = length(intersect(top10, sv[order(-total, token)][1:min(10L, .N)]$token)),
             indirect_ratio = if (sum(base$indirect) > 0) sum(sv$indirect) / sum(base$indirect) else NA_real_)
}))

# ---------------------------------------------------------------------------------------------------------------
# figura: i token più tenuti e i protocolli che li tengono
# ---------------------------------------------------------------------------------------------------------------
top_t <- names(sort(held, decreasing = TRUE))[1:min(MAP_TOKENS, sum(held > 0))]
fe <- h[token %in% top_t]
fe[, share := usd / tvl[protocol]]
fe <- fe[share >= MAP_SHARE | usd >= MAP_USD]
fg <- graph_from_data_frame(data.table(from = paste0("p:", fe$protocol), to = paste0("t:", fe$token), weight = sqrt(fe$share)), directed = FALSE)
xy <- xn_layout(fg, seed = 3L, weights = E(fg)$weight, niter = 1500L)
vn <- V(fg)$name
is_t <- startsWith(vn, "t:")
nm <- sub("^[pt]:", "", vn)
fig_nodes <- data.table(id = vn, label = ifelse(is_t, nm, P$name[match(nm, P$protocol)]), kind = ifelse(is_t, "token", "protocol"),
                        x = xy[, 1], y = xy[, 2], value = ifelse(is_t, held[nm], tvl[nm]), community = memb[vn],
                        category = ifelse(is_t, "", P$category[match(nm, P$protocol)]), bridge = ifelse(is_t, 0L, P$bridge[match(nm, P$protocol)]))
fig_edges <- data.table(s = paste0("t:", fe$token), t = paste0("p:", fe$protocol), usd = fe$usd, share = fe$share)

xn_write_json(list(
  generated = format(Sys.time(), "%Y-%m-%dT%H:%M:%SZ", tz = "UTC"),
  params = list(loss = LOSS, threshold = THRESHOLD, min_stress = MIN_STRESS, n_null = N_NULL, map_tokens = MAP_TOKENS, map_share = MAP_SHARE, map_usd = MAP_USD),
  desc = desc, central_tokens = central_t[held > 0][order(-held)][1:min(.N, 400L)], central_protocols = central_p[order(-value)],
  cycles = cycles, stress = st[order(-total, token)], rho = rho, targeted = targeted, communities = communities, top_pairs = top_pairs,
  robust = robust, figure = list(nodes = fig_nodes, edges = fig_edges),
  membership = data.table(node = names(memb), community = as.integer(memb))),
  file.path(work, "map_r.json"))
xn_log("mappa scritta: ", nrow(st), " token nella tabella del danno, ", communities$n, " comunità, modularità ", round(co$modularity, 3))
