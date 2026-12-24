# NA 2 - Misure sulla rete dei legami che le società dichiarano nei bilanci: clienti, fornitori, concorrenti.
#
# L è una tabella con una riga per legame: source (chi scrive), target (chi è nominato), kind ("customer": chi scrive
# vende a chi è nominato; "supplier": compra da lui o dipende da lui; "competitor": gli fa concorrenza). Un legame ha
# un verso: lo dichiara una società sola, e l'altra può non saperne niente o non dirlo.

NA2_KINDS <- c("customer", "supplier", "competitor")

# Tabella dei legami ripulita: senza righe ripetute, senza legami di una società con se stessa, senza tipi sconosciuti.
na2_links <- function(L) {
  L <- unique(as.data.table(L)[, .(source = as.character(source), target = as.character(target), kind = as.character(kind))])
  L[source != target & kind %in% NA2_KINDS & nzchar(source) & nzchar(target)]
}

# Rete diretta dei legami di uno o più tipi: un arco da chi scrive a chi è nominato, uno solo per coppia ordinata.
na2_graph <- function(L, nodes = sort(unique(c(L$source, L$target))), kinds = NA2_KINDS) {
  E <- unique(L[kind %in% kinds, .(source, target)])
  graph_from_data_frame(E, directed = TRUE, vertices = data.frame(name = nodes))
}

# Rete dei contatti, senza verso: due società sono unite se una delle due nomina l'altra, in qualunque modo. Il peso è
# il numero di dichiarazioni tra le due (da una a sei: tre tipi, due versi).
na2_ties <- function(L, nodes = sort(unique(c(L$source, L$target)))) {
  E <- L[, .(a = pmin(source, target), b = pmax(source, target))][, .(weight = .N), by = .(a, b)]
  graph_from_data_frame(E, directed = FALSE, vertices = data.frame(name = nodes))
}

# Le più nominate: per ogni tipo, da quante società una società è nominata.
na2_named <- function(L, top = 10L) {
  N <- L[, .(n = uniqueN(source)), by = .(kind, id = target)][order(kind, -n, id)]
  N[, head(.SD, top), by = kind]
}

# Scambi di archi che conservano, oltre ai gradi, la classe di chi è nominato: due archi a->b e c->d si scambiano i
# bersagli solo se b e d sono della stessa classe. Ogni società nomina così lo stesso numero di società di ciascuna
# classe ed è nominata lo stesso numero di volte. Uno scambio che darebbe un arco su sé stessi o un doppione è
# scartato. e: matrice m x 2 di indici interi; cls: per ogni arco, la classe del suo bersaglio.
na2_swap_within <- function(e, cls, niter) {
  m <- nrow(e)
  s <- e[, 1]
  t <- e[, 2]
  if (m < 2L || niter < 1L) return(cbind(s, t))
  n <- max(e)
  A <- matrix(FALSE, n, n)
  A[e] <- TRUE
  by <- unname(split(seq_len(m), cls))
  of <- integer(m)
  for (k in seq_along(by)) of[by[[k]]] <- k
  first <- sample.int(m, niter, replace = TRUE)
  u <- runif(niter)
  for (x in seq_len(niter)) {
    i <- first[x]
    g <- by[[of[i]]]
    if (length(g) < 2L) next
    j <- g[ceiling(u[x] * length(g))]
    si <- s[i]; sj <- s[j]; ti <- t[i]; tj <- t[j]
    if (si == sj || ti == tj || si == tj || sj == ti || A[si, tj] || A[sj, ti]) next
    A[si, ti] <- FALSE
    A[sj, tj] <- FALSE
    A[si, tj] <- TRUE
    A[sj, ti] <- TRUE
    t[i] <- tj
    t[j] <- ti
  }
  cbind(s, t)
}

# Reciprocità di un tipo di legame tra le società di cui si è letto il bilancio: delle dichiarazioni "A nomina B", quante
# sono ricambiate da B. Solo tra società che scrivono tutte e due, perché le altre non possono ricambiare. Due confronti:
#  * reti casuali in cui ogni società nomina lo stesso numero di società ed è nominata dallo stesso numero di società
#    (scambi di archi che conservano i gradi): la reciprocità osservata è più di quella che danno i gradi da soli?
#  * con sector (settore di ogni società), reti casuali in cui in più ogni società nomina lo stesso numero di società
#    di ciascun settore: è più di quella che dà il nominare società dello stesso mestiere? Una società senza settore fa
#    classe a sé: i suoi archi restano dove sono.
na2_reciprocity <- function(L, filers, kind = "competitor", runs = 200L, seed = 1L, sector = NULL) {
  k <- kind
  E <- unique(L[kind == k & source %in% filers & target %in% filers, .(source, target)])
  m <- nrow(E)
  out <- list(kind = kind, links = m, mutual = 0L, share = NA_real_, null_mean = NA_real_, null_sd = NA_real_, z = NA_real_, runs = 0L,
              same_sector = NA_integer_, sector_mean = NA_real_, sector_sd = NA_real_, sector_z = NA_real_, sector_runs = 0L)
  if (!is.null(sector)) {
    a <- sector[E$source]
    b <- sector[E$target]
    out$same_sector <- sum(!is.na(a) & !is.na(b) & nzchar(a) & a == b)
  }
  if (m < 2L) return(out)
  g <- graph_from_data_frame(E, directed = TRUE)
  mutual <- function(e) sum(paste(e[, 2], e[, 1]) %in% paste(e[, 1], e[, 2]))
  e0 <- as_edgelist(g, names = FALSE)
  out$mutual <- mutual(e0)
  out$share <- out$mutual / m
  if (m < 10L || runs < 2L) return(out)
  set.seed(seed)
  null <- vapply(seq_len(runs), function(i) mutual(as_edgelist(rewire(g, with = keeping_degseq(loops = FALSE, niter = 20L * m)), names = FALSE)) / m, numeric(1))
  out$runs <- as.integer(runs)
  out$null_mean <- mean(null)
  out$null_sd <- sd(null)
  out$z <- if (out$null_sd > 0) (out$share - out$null_mean) / out$null_sd else NA_real_
  if (is.null(sector)) return(out)
  who <- V(g)$name
  sec <- sector[who]
  sec[is.na(sec) | !nzchar(sec)] <- paste0("?", who[is.na(sec) | !nzchar(sec)])
  cls <- unname(sec[e0[, 2]])
  set.seed(seed + 1L)
  kept <- vapply(seq_len(runs), function(i) mutual(na2_swap_within(e0, cls, 20L * m)) / m, numeric(1))
  out$sector_runs <- as.integer(runs)
  out$sector_mean <- mean(kept)
  out$sector_sd <- sd(kept)
  out$sector_z <- if (out$sector_sd > 0) (out$share - out$sector_mean) / out$sector_sd else NA_real_
  out
}

# Conferme incrociate tra due bilanci: A scrive che B è suo cliente; B, se scrive anche lui, scrive che A è un suo
# fornitore? E viceversa. Rende, per i due tipi, quante dichiarazioni potevano essere confermate e quante lo sono.
na2_confirmed <- function(L, filers) {
  one <- function(k, mirror) {
    said <- unique(L[kind == k & target %in% filers, .(source, target)])
    back <- unique(L[kind == mirror, .(source = target, target = source)])
    list(said = nrow(said), confirmed = nrow(merge(said, back, by = c("source", "target"))))
  }
  list(customer = one("customer", "supplier"), supplier = one("supplier", "customer"))
}

# Comunità della rete dei contatti (Louvain, seme fisso). Rende il gruppo di ogni nodo con almeno un legame, numerato
# dal gruppo più grande.
na2_communities <- function(tg, seed = 1L) {
  keep <- which(degree(tg) > 0)
  if (!length(keep)) return(setNames(integer(0), character(0)))
  sub <- induced_subgraph(tg, keep)
  set.seed(seed)
  m <- membership(cluster_louvain(sub, weights = E(sub)$weight))
  size <- sort(table(m), decreasing = TRUE)
  setNames(match(as.character(m), names(size)), V(sub)$name)
}

# Quanto le comunità ricalcano i settori: informazione mutua normalizzata tra il gruppo e il settore delle società
# che hanno un settore. Il confronto è con le comunità trovate, allo stesso modo, in reti casuali con gli stessi
# gradi e gli stessi pesi (scambi di archi che conservano i gradi; i pesi osservati sono poi ridati a caso agli archi,
# perché lo scambio non li conserva): in quelle un gruppo non può sapere niente dei settori, se non per quanto i gradi
# stessi dipendono dal settore.
na2_sector_match <- function(tg, member, sector, runs = 100L, seed = 1L) {
  sector <- sector[nzchar(sector)]
  common <- intersect(names(member), names(sector))
  out <- list(nodes = length(common), groups = length(unique(member)), sectors = length(unique(sector[common])),
              nmi = NA_real_, null_mean = NA_real_, null_sd = NA_real_, z = NA_real_, runs = 0L)
  if (length(common) < 10L || out$sectors < 2L || out$groups < 2L) return(out)
  out$nmi <- xn_nmi(member, sector)
  if (runs < 2L) return(out)
  keep <- which(degree(tg) > 0)
  sub <- induced_subgraph(tg, keep)
  set.seed(seed)
  null <- vapply(seq_len(runs), function(i) {
    h <- rewire(sub, with = keeping_degseq(loops = FALSE, niter = 20L * ecount(sub)))
    E(h)$weight <- E(sub)$weight[sample.int(ecount(sub))]
    m <- membership(cluster_louvain(h, weights = E(h)$weight))
    xn_nmi(setNames(as.integer(m), V(h)$name), sector)
  }, numeric(1))
  out$runs <- as.integer(runs)
  out$null_mean <- mean(null, na.rm = TRUE)
  out$null_sd <- sd(null, na.rm = TRUE)
  out$z <- if (isTRUE(out$null_sd > 0)) (out$nmi - out$null_mean) / out$null_sd else NA_real_
  out
}

# Una riga per comunità: quante società, il settore più frequente tra quelle che ne hanno uno e la quota che copre,
# le società con più legami.
na2_describe <- function(tg, member, sector, top = 4L) {
  if (!length(member)) return(data.table(group = integer(), size = integer(), sector = character(), share = numeric(), top = list()))
  deg <- degree(tg)[names(member)]
  D <- data.table(id = names(member), group = as.integer(member), deg = as.numeric(deg), sector = ifelse(is.na(sector[names(member)]), "", sector[names(member)]))
  D[, {
    s <- sector[nzchar(sector)]
    tab <- sort(table(s), decreasing = TRUE)
    list(size = .N, sector = if (length(tab)) names(tab)[1] else "", share = if (length(tab)) as.numeric(tab[1]) / length(s) else NA_real_,
         top = list(id[order(-deg, id)][seq_len(min(top, .N))]))
  }, by = group][order(group)]
}
