# NA 3 - Funzioni della rete protocolli-token e della propagazione delle perdite. Lo script na3_contagion.R le usa
# per la mappa, per gli scenari e per la verifica storica; le prove (tests/test_na3_r.py) le usano su reti scritte a mano.
#
# Oggetto "rete" (na3_net): lista con
#   P      data.table dei protocolli: protocol, name, category, tvl (somma dei token tenuti più `other`), other
#          (parte del valore senza composizione o sotto la soglia: non perde mai valore)
#   tokens vettore dei simboli
#   H      matrice protocolli x token, dollari tenuti
#   claims data.table: token, issuer (protocollo), type ("share" quota del valore del protocollo, "debt" debito
#          garantito dal valore del protocollo), debt (dollari di debito in circolazione, solo per "debt")
#   par    data.table: token, source (il token si crea alla pari consegnando `source`: non può valere più di `source`)

na3_net <- function(P, holdings, claims = NULL, par = NULL) {
  P <- copy(as.data.table(P))
  holdings <- as.data.table(holdings)[usd > 0 & protocol %in% P$protocol]
  if (anyDuplicated(P$protocol)) stop("protocolli ripetuti")
  if (anyDuplicated(holdings[, .(protocol, token)])) stop("coppie protocollo-token ripetute")
  empty_claims <- data.table(token = character(), issuer = character(), type = character(), debt = numeric())
  empty_par <- data.table(token = character(), source = character())
  claims <- if (is.null(claims) || !nrow(claims)) empty_claims else as.data.table(claims)[issuer %in% P$protocol, .(token, issuer, type, debt = as.numeric(debt))]
  par <- if (is.null(par) || !nrow(par)) empty_par else unique(as.data.table(par)[token != source, .(token, source)])
  if (anyDuplicated(claims$token)) stop("un token ha più di un emittente")
  if (!all(claims$type %in% c("share", "debt"))) stop("tipo di legame sconosciuto")
  if (any(claims$type == "debt" & !(is.finite(claims$debt) & claims$debt > 0))) stop("debito mancante per un token di tipo debt")
  tokens <- sort(unique(c(holdings$token, claims$token, par$token, par$source)))
  H <- matrix(0, nrow(P), length(tokens), dimnames = list(P$protocol, tokens))
  H[cbind(match(holdings$protocol, P$protocol), match(holdings$token, tokens))] <- holdings$usd
  if (!"other" %in% names(P)) P[, other := 0]
  P[is.na(other) | other < 0, other := 0]
  P[, tvl := rowSums(H) + other]
  list(P = P, tokens = tokens, H = H, claims = claims, par = par, S = na3_sparse(H))
}

# Le posizioni come elenco ordinato per protocollo: il valore di ogni protocollo dati i valori dei token si ottiene
# con una somma cumulata, molto più in fretta che con il prodotto per la matrice piena.
na3_sparse <- function(H) {
  idx <- which(H > 0, arr.ind = TRUE)
  o <- order(idx[, 1])
  i <- idx[o, 1]
  list(j = idx[o, 2], w = H[idx][o], rows = unique(i), ends = cumsum(rle(i)$lengths), n = nrow(H))
}

na3_values <- function(S, x, other) {
  out <- other
  if (length(S$w)) {
    cs <- cumsum(S$w * x[S$j])[S$ends]
    out[S$rows] <- out[S$rows] + cs - c(0, cs[-length(cs)])
  }
  out
}

# Propagazione. shocks: vettore con nome, perdita di ogni token colpito (0.2 = perde il 20%).
# rule: come si valuta un token di debito quando il suo emittente perde valore
#   "clearing"  Eisenberg-Noe: vale min(1, garanzie / debito); finché le garanzie coprono il debito non perde nulla
#   "debtrank"  alla Battiston et al. / Bardoscia et al.: perde in proporzione alla perdita del cuscinetto
#               (garanzie meno debito); senza cuscinetto, in proporzione alle garanzie
#   "prorata"   come una quota: perde in proporzione alla perdita delle garanzie
# Un token di tipo "share" vale sempre in proporzione a ciò che resta al protocollo dopo il debito.
# Le garanzie che la fonte non vede (debito oltre il valore tenuto) si assumono intatte.
# use_par: applica i legami di creazione alla pari (il token non vale più del token da cui si crea).
# Si parte da tutti i valori a 1 e si scende fino al punto fisso (il più alto: nessuna perdita che non sia imposta
# dai conti). Rende i valori finali dei token, il giro in cui ogni token è stato toccato, i valori dei protocolli
# e il debito rimasto scoperto.
na3_clear <- function(net, shocks, rule = c("clearing", "debtrank", "prorata"), use_par = TRUE, tol = 1e-10, max_iter = 500L) {
  rule <- match.arg(rule)
  tokens <- net$tokens
  H <- net$H
  P <- net$P
  nP <- nrow(P)
  other <- P$other
  shocks <- shocks[names(shocks) %in% tokens]
  if (any(!is.finite(shocks) | shocks < 0 | shocks > 1)) stop("perdite fuori da [0, 1]")
  x <- setNames(rep(1, length(tokens)), tokens)
  round_of <- setNames(rep(NA_integer_, length(tokens)), tokens)
  x[names(shocks)] <- 1 - shocks
  round_of[names(shocks)[shocks > 0]] <- 0L
  fixed <- match(names(shocks), tokens)
  cl <- net$claims
  A0 <- P$tvl
  debt_of <- rep(0, nP)
  if (nrow(cl)) {
    is_debt <- cl$type == "debt"
    qi <- match(cl$issuer, P$protocol)
    ti <- match(cl$token, tokens)
    if (any(is_debt)) {
      d <- tapply(cl$debt[is_debt], qi[is_debt], sum)
      debt_of[as.integer(names(d))] <- d
    }
  }
  unseen <- pmax(0, debt_of - A0)                       # garanzie non viste dalla fonte: intatte per ipotesi
  cushion0 <- A0 + unseen - debt_of                     # ciò che resta dopo il debito, prima dello scenario
  pt <- match(net$par$token, tokens)
  ps <- match(net$par$source, tokens)
  free <- !(pt %in% fixed)                              # il valore di un token colpito è dato: nessun legame lo cambia
  pt <- pt[free]
  ps <- ps[free]
  iter <- 0L
  repeat {
    iter <- iter + 1L
    A1 <- na3_values(net$S, x, other)
    v <- x
    if (nrow(cl)) {
      assets <- A1[qi] + unseen[qi]
      cushion <- pmax(0, assets - debt_of[qi])
      share_value <- ifelse(cushion0[qi] > 0, cushion / cushion0[qi], ifelse(A0[qi] > 0, A1[qi] / A0[qi], 1))
      debt_value <- switch(rule,
        clearing = pmin(1, assets / debt_of[qi]),
        debtrank = ifelse(cushion0[qi] > 0, cushion / cushion0[qi], pmin(1, assets / debt_of[qi])),
        prorata = assets / (A0[qi] + unseen[qi]))
      v[ti] <- pmin(v[ti], ifelse(is_debt, debt_value, share_value))
    }
    if (use_par && length(pt)) {
      # più passate nello stesso giro: una catena A <- B <- C si chiude senza aspettare i giri successivi
      for (k in seq_len(length(pt) + 1L)) {
        changed <- FALSE
        for (j in seq_along(pt)) if (v[[ps[j]]] < v[[pt[j]]] - tol) { v[[pt[j]]] <- v[[ps[j]]]; changed <- TRUE }
        if (!changed) break
      }
    }
    v <- pmin(pmax(v, 0), x)                            # i valori non risalgono mai
    v[fixed] <- x[fixed]
    newly <- is.na(round_of) & v < 1 - 1e-9
    round_of[newly] <- iter + 1L
    done <- max(abs(v - x)) < tol
    x <- v
    if (done || iter >= max_iter) break
  }
  A1 <- na3_values(net$S, x, other)
  direct <- if (length(shocks)) as.vector(H[, names(shocks), drop = FALSE] %*% shocks) else rep(0, nP)
  # giro del protocollo: 1 se tiene un token colpito all'inizio, altrimenti il giro più basso tra i token toccati che tiene
  pr <- rep(NA_integer_, nP)
  hit <- which(x < 1 - 1e-9)
  if (length(hit)) {
    tr <- pmax(1L, round_of[hit])
    for (r in sort(unique(tr))) {
      holds <- rowSums(H[, hit[tr == r], drop = FALSE] > 0) > 0
      pr[holds & is.na(pr)] <- r
    }
  }
  loss <- A0 - A1
  loss[abs(loss) < 1e-6 * pmax(A0, 1)] <- 0             # resti di arrotondamento
  list(x = x, round = round_of, iterations = iter, converged = iter < max_iter,
       protocols = list(protocol = P$protocol, before = A0, after = A1, loss = loss, direct = direct,
                        indirect = ifelse(loss - direct > 1e-6 * pmax(A0, 1), loss - direct, 0),
                        share = ifelse(A0 > 0, loss / A0, 0), round = pr),
       # debito scoperto: quanto manca alle garanzie (viste e non viste) per coprire il debito di ogni emittente
       unpaid = sum(pmax(0, debt_of - (A1 + unseen))))
}

# Riassunto di uno scenario: le cifre che servono a confrontare i token tra loro.
na3_summary <- function(net, res, threshold = 0.05) {
  p <- res$protocols
  list(direct = sum(p$direct), indirect = sum(p$indirect), total = sum(p$loss),
       amplification = if (sum(p$direct) > 0) sum(p$loss) / sum(p$direct) else NA_real_,
       protocols_hit = sum(p$loss > 0), protocols_over = sum(p$share >= threshold),
       tokens_hit = sum(res$x < 1 - 1e-9) - sum(res$round == 0L, na.rm = TRUE), unpaid = res$unpaid,
       rounds = suppressWarnings(max(c(0L, res$round), na.rm = TRUE)), converged = res$converged)
}

# Grafo orientato delle dipendenze: un arco A -> B dice che una perdita di A passa a B.
#   token -> protocollo che lo tiene (peso: quota del valore del protocollo)
#   protocollo -> token che emette (peso 1)
#   token -> token che si crea alla pari da esso (peso 1)
na3_graph <- function(net, min_share = 0) {
  H <- net$H
  idx <- which(H > 0, arr.ind = TRUE)
  share <- H[idx] / net$P$tvl[idx[, 1]]
  keep <- share >= min_share
  E <- rbind(
    data.table(from = paste0("t:", net$tokens[idx[keep, 2]]), to = paste0("p:", net$P$protocol[idx[keep, 1]]), weight = share[keep],
               usd = H[idx][keep], kind = "holds"),
    if (nrow(net$claims)) data.table(from = paste0("p:", net$claims$issuer), to = paste0("t:", net$claims$token), weight = 1, usd = NA_real_,
                                     kind = net$claims$type),
    if (nrow(net$par)) data.table(from = paste0("t:", net$par$source), to = paste0("t:", net$par$token), weight = 1, usd = NA_real_, kind = "par"))
  V <- rbind(data.table(name = paste0("p:", net$P$protocol), kind = "protocol", label = net$P$name, value = net$P$tvl),
             data.table(name = paste0("t:", net$tokens), kind = "token", label = net$tokens, value = colSums(H)))
  graph_from_data_frame(E, directed = TRUE, vertices = V)
}

# ---------------------------------------------------------------------------------------------------------------
# Lettura delle tabelle scritte da xn/na3.py (dizionario dei dati in docs/na3.md)
# ---------------------------------------------------------------------------------------------------------------
na3_read <- function(work) {
  P <- xn_read_gz(file.path(work, "protocols.csv.gz"), c(protocol = "character", name = "character", category = "character", tvl = "numeric",
                                                         other = "numeric", bridge = "integer", usable = "integer"))
  holdings <- xn_read_gz(file.path(work, "holdings.csv.gz"), c(protocol = "character", token = "character", usd = "numeric"))
  claims <- xn_read_gz(file.path(work, "claims.csv.gz"), c(token = "character", issuer = "character", type = "character", debt = "numeric"))
  par <- xn_read_gz(file.path(work, "par.csv.gz"), c(token = "character", source = "character"))
  tk <- xn_read_gz(file.path(work, "tokens.csv.gz"), c(token = "character", id = "character", held = "numeric", holders = "integer",
                                                       stable = "integer", mechanism = "character", peg = "character"))
  net <- na3_net(P, holdings, claims, par)
  net$info <- tk[match(net$tokens, token)]
  net$info[is.na(token), token := net$tokens[is.na(net$info$token)]]
  net
}

# Una variante della stessa rete: solo alcuni protocolli, solo le posizioni sopra una soglia, con o senza ponti.
na3_variant <- function(net, protocols = NULL, min_usd = 0, bridges = TRUE) {
  P <- copy(net$P)
  if (!is.null(protocols)) P <- P[protocol %in% protocols]
  if (!bridges) P <- P[bridge == 0L]
  idx <- which(net$H > 0, arr.ind = TRUE)
  h <- data.table(protocol = net$P$protocol[idx[, 1]], token = net$tokens[idx[, 2]], usd = net$H[idx])
  small <- h[protocol %in% P$protocol & usd < min_usd, .(extra = sum(usd)), by = protocol]
  P[small, other := other + i.extra, on = "protocol"]
  out <- na3_net(P[, .(protocol, name, category, other, bridge, usable)], h[usd >= min_usd], net$claims, net$par)
  out$info <- net$info[match(out$tokens, token)]
  out
}

# Tabella del danno: uno scenario per token, tutti con la stessa perdita. I ponti restano nella rete (passano le
# perdite a chi tiene i token che emettono) ma non entrano nelle somme: il loro valore riappare sulla catena d'arrivo.
na3_stress <- function(net, tokens, loss = 0.25, rule = "clearing", use_par = TRUE, threshold = 0.05) {
  counted <- if ("bridge" %in% names(net$P)) net$P$bridge == 0L else rep(TRUE, nrow(net$P))
  n <- length(tokens)
  out <- list(token = tokens, direct = numeric(n), indirect = numeric(n), total = numeric(n), protocols_hit = integer(n), protocols_over = integer(n),
              tokens_hit = integer(n), unpaid = numeric(n), rounds = integer(n), bridged = numeric(n))
  for (i in seq_len(n)) {
    r <- na3_clear(net, setNames(loss, tokens[i]), rule, use_par)
    p <- r$protocols
    out$direct[i] <- sum(p$direct[counted])
    out$indirect[i] <- sum(p$indirect[counted])
    out$total[i] <- sum(p$loss[counted])
    out$protocols_hit[i] <- sum(p$loss[counted] > 0)
    out$protocols_over[i] <- sum(p$share[counted] >= threshold)
    out$tokens_hit[i] <- sum(r$x < 1 - 1e-9) - 1L
    out$unpaid[i] <- r$unpaid
    out$rounds[i] <- suppressWarnings(max(c(0L, r$round), na.rm = TRUE))
    out$bridged[i] <- sum(p$loss[!counted])
  }
  as.data.table(out)
}

# Somiglianza dei portafogli tra protocolli: coseno tra i vettori delle quote (quanta parte del valore in ogni token).
na3_overlap <- function(H, tvl) {
  S <- H / pmax(tvl, 1)
  n <- sqrt(rowSums(S^2))
  keep <- n > 0
  C <- tcrossprod(S[keep, , drop = FALSE] / n[keep])
  diag(C) <- NA
  C
}

# Modello nullo: scambia a coppie i token tra le posizioni, così ogni protocollo tiene lo stesso numero di token e
# gli stessi importi, e ogni token è tenuto dallo stesso numero di protocolli; cambia solo chi tiene cosa.
na3_shuffle <- function(h, swaps = 10L, seed = 1L) {
  set.seed(seed)
  ps <- unique(h$protocol)
  ts <- unique(h$token)
  p <- match(h$protocol, ps)
  t <- match(h$token, ts)
  M <- matrix(FALSE, length(ps), length(ts))
  M[cbind(p, t)] <- TRUE
  n <- length(p)
  draws <- matrix(sample.int(n, 2L * swaps * n, replace = TRUE), ncol = 2L)
  for (i in seq_len(nrow(draws))) {
    a <- draws[i, 1L]; b <- draws[i, 2L]
    if (t[a] == t[b] || p[a] == p[b] || M[p[a], t[b]] || M[p[b], t[a]]) next
    M[p[a], t[a]] <- FALSE; M[p[b], t[b]] <- FALSE
    M[p[a], t[b]] <- TRUE; M[p[b], t[a]] <- TRUE
    tmp <- t[a]; t[a] <- t[b]; t[b] <- tmp
  }
  data.table(protocol = h$protocol, token = ts[t], usd = h$usd)
}

# Comunità sulla rete bipartita delle posizioni (peso: quota del valore del protocollo), con Louvain a seme fisso.
na3_communities <- function(h, tvl, seed = 1L) {
  e <- data.table(from = paste0("p:", h$protocol), to = paste0("t:", h$token), weight = h$usd / pmax(tvl[h$protocol], 1))
  g <- graph_from_data_frame(e, directed = FALSE)
  set.seed(seed)
  cl <- cluster_louvain(g, weights = E(g)$weight)
  list(graph = g, membership = setNames(as.integer(membership(cl)), V(g)$name), modularity = modularity(g, membership(cl), weights = E(g)$weight))
}
