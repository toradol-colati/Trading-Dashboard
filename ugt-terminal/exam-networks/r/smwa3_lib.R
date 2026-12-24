# SMWA 3 - Funzioni della rete dei gruppi: chi ha annunciato gli stessi pump di chi.
#
# M è la tabella delle appartenenze: una riga per pump e gruppo che lo ha annunciato, con colonne
#   event  numero del pump     day  giorno (testo AAAA-MM-GG)     group  nome del gruppo
#   t      secondi (UTC) del primo annuncio di quel gruppo per quel pump

# Per ogni coppia di gruppi attivi in periodi che si sovrappongono: pump in comune, quanti ne darebbe il caso, prova.
#   universo  i pump (di qualunque gruppo) nei giorni in cui entrambi erano attivi: N
#   na, nb    i pump dei due gruppi in quei giorni
#   attesi    na * nb / N: i pump in comune se ciascuno scegliesse i suoi a caso tra gli N
#   p         probabilità di averne almeno tanti quanti gli osservati (ipergeometrica)
# Ordine: a_first e b_first contano in quanti pump in comune ha scritto prima l'uno o l'altro (stesso secondo: nessuno
# dei due); lag è il distacco mediano in secondi, positivo se a precede b.
smwa3_pairs <- function(M) {
  M <- unique(as.data.table(M), by = c("event", "group"))
  G <- M[, .(pumps = .N, from = min(day), to = max(day)), by = group][order(group)]
  E <- unique(M[, .(event, day)])
  S <- merge(M[, .(event, a = group, ta = t)], M[, .(event, b = group, tb = t)], by = "event", allow.cartesian = TRUE)[a < b]
  sh <- S[, .(shared = .N, a_first = sum(tb > ta), b_first = sum(tb < ta), lag = as.numeric(median(tb - ta))), by = .(a, b)]
  P <- CJ(a = G$group, b = G$group)[a < b]
  if (!nrow(P)) return(list(G = G, P = data.table(a = character(), b = character(), shared = integer(), a_first = integer(), b_first = integer(),
                                                   lag = numeric(), N = integer(), na = integer(), nb = integer(), expected = numeric(), p = numeric())))
  P <- merge(P, G[, .(a = group, fa = from, la = to)], by = "a")
  P <- merge(P, G[, .(b = group, fb = from, lb = to)], by = "b")
  P[, `:=`(w0 = pmax(fa, fb), w1 = pmin(la, lb))]
  P <- P[w0 <= w1]
  P[, c("N", "na", "nb") := {
    inside <- E$event[E$day >= w0 & E$day <= w1]
    list(length(inside), sum(M$group == a & M$event %in% inside), sum(M$group == b & M$event %in% inside))
  }, by = .(a, b)]
  P <- merge(P, sh, by = c("a", "b"), all.x = TRUE)
  for (j in c("shared", "a_first", "b_first")) set(P, which(is.na(P[[j]])), j, 0L)
  P[, expected := na * nb / N]
  P[, p := ifelse(shared > 0L, phyper(shared - 1, na, N - na, nb, lower.tail = FALSE), 1)]
  setcolorder(P, c("a", "b", "shared", "a_first", "b_first", "lag", "N", "na", "nb", "expected", "p"))
  list(G = G, P = P[order(a, b), .(a, b, shared, a_first, b_first, lag, N, na, nb, expected, p)])
}

# Legami tenuti: p sotto alpha diviso il numero di coppie messe alla prova (Bonferroni).
smwa3_keep <- function(P, alpha = 0.01) {
  if (!nrow(P)) return(logical(0))
  P$shared > 0L & P$p < alpha / nrow(P)
}

# Rete dei legami tenuti, comunità (Louvain sui pesi, seme fisso) e misure per gruppo: pumps (pump annunciati), from e to
# (primo e ultimo giorno), crowd (pump annunciati insieme ad altri gruppi), first (di questi, quelli in cui il gruppo ha
# scritto per primo, anche a pari merito), degree, strength (pump in comune sommati sui legami tenuti), community.
smwa3_network <- function(M, alpha = 0.01, seed = 1L) {
  x <- smwa3_pairs(M)
  G <- x$G
  P <- x$P
  P[, keep := smwa3_keep(P, alpha)]
  K <- P[keep == TRUE]
  g <- graph_from_data_frame(K[, .(a, b, weight = shared)], directed = FALSE, vertices = G[, .(name = group)])
  set.seed(seed)
  cl <- if (ecount(g) > 0L) cluster_louvain(g, weights = E(g)$weight) else NULL
  mem <- if (is.null(cl)) setNames(seq_len(vcount(g)), V(g)$name) else setNames(as.integer(membership(cl)), V(g)$name)
  # numerazione delle comunità: dalla più grande, i gruppi senza legami tutti nella comunità 0
  deg <- degree(g)
  size <- table(mem[deg > 0])
  ord <- names(size)[order(-as.integer(size), as.integer(names(size)))]
  com <- setNames(rep(0L, vcount(g)), V(g)$name)
  com[deg > 0] <- match(as.character(mem[deg > 0]), ord)
  Mu <- unique(as.data.table(M), by = c("event", "group"))
  crowd <- Mu[, n := .N, by = event][n >= 2L]
  crowd[, tmin := min(t), by = event]
  fs <- crowd[, .(crowd = .N, first = sum(t == tmin)), by = group]
  G <- merge(G, fs, by = "group", all.x = TRUE)
  for (j in c("crowd", "first")) set(G, which(is.na(G[[j]])), j, 0L)
  G[, `:=`(degree = as.integer(deg[group]), strength = as.numeric(strength(g, weights = E(g)$weight)[group]), community = as.integer(com[group]))]
  list(G = G, P = P, g = g, modularity = if (is.null(cl)) NA_real_ else modularity(g, membership(cl), weights = E(g)$weight))
}

# Le stesse prove dopo aver scambiato a caso i gruppi tra gli annunci dello stesso anno: ogni gruppo conserva il numero
# di annunci di ogni anno, ogni pump il numero di gruppi (salvo doppioni). Rende i legami tenuti in ogni prova.
smwa3_shuffled <- function(M, alpha = 0.01, runs = 20L, seed = 1L) {
  M <- unique(as.data.table(M), by = c("event", "group"))
  set.seed(seed)
  vapply(seq_len(runs), function(i) {
    X <- copy(M)
    X[, group := if (.N > 1L) sample(group) else group, by = substr(day, 1, 4)]
    P <- smwa3_pairs(X)$P
    sum(smwa3_keep(P, alpha))
  }, numeric(1))
}
