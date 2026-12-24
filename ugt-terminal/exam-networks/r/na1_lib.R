# NA 1 - Funzioni della rete dei fondi: chi possiede che cosa, quali fondi sono la stessa cosa, che cosa succede a
# un fondo quando gli altri devono vendere.
#
# La rete è bipartita: da una parte i fondi, dall'altra le società; un legame dice che il fondo possiede la società e
# pesa quanto la quota del patrimonio del fondo investita in quella società. W è la matrice fondi x società dei pesi
# (righe con nome), A il patrimonio netto di ogni fondo in dollari.
#
# Riferimenti. Modello casuale e legami confermati: Saracco, Di Clemente, Gabrielli, Squartini (2015), "Randomizing
# bipartite networks: the case of the World Trade Web", Scientific Reports 5, 10595; Saracco, Straka, Di Clemente,
# Gabrielli, Caldarelli, Squartini (2017), "Inferring monopartite projections of bipartite networks: an entropy-based
# approach", New Journal of Physics 19, 053022. La stessa idea sui portafogli: Gualdi, Cimini, Primicerio, Di Clemente,
# Challet (2016), "Statistically validated network of portfolio overlaps and systemic risk", Scientific Reports 6, 39467.
# Vendite forzate: Greenwood, Landier, Thesmar (2015), "Vulnerable banks", Journal of Financial Economics 115, 471-485;
# Fricke, Fricke (2021), "Vulnerable asset management? The case of mutual funds", Journal of Financial Stability 52, 100800.

# Matrice dei pesi da una tabella lunga (fund, issuer, w). Le righe seguono `funds`, le colonne le società presenti.
na1_matrix <- function(H, funds = sort(unique(H$fund))) {
  H <- as.data.table(H)[w > 0 & fund %in% funds, .(w = sum(w)), by = .(fund, issuer)]
  issuers <- sort(unique(H$issuer))
  W <- matrix(0, nrow = length(funds), ncol = length(issuers), dimnames = list(funds, issuers))
  if (nrow(H)) W[cbind(match(H$fund, funds), match(H$issuer, issuers))] <- H$w
  W
}

# Sovrapposizione di due fondi: la parte di portafoglio che hanno in comune, cioè la somma, società per società, del
# peso più piccolo dei due. Va da 0 (nessuna società in comune) al peso investito in società dal fondo meno investito
# (due fondi identici investiti al 99% si sovrappongono per il 99%).
na1_overlap <- function(W) {
  n <- nrow(W)
  O <- matrix(0, n, n, dimnames = list(rownames(W), rownames(W)))
  for (a in seq_len(n)) {
    O[a, a] <- sum(W[a, ])
    if (a < n) for (b in (a + 1L):n) O[a, b] <- O[b, a] <- sum(pmin(W[a, ], W[b, ]))
  }
  O
}

# ----------------------------------------------------------------------------------------------------------------------
# Modello casuale: la rete bipartita più casuale possibile tra quelle in cui, in media, ogni fondo possiede tante
# società quante ne possiede davvero e ogni società è posseduta da tanti fondi quanti la possiedono davvero.
# In quella rete il fondo a possiede la società i con probabilità p = x_a y_i / (1 + x_a y_i), e i legami sono
# indipendenti. x e y si trovano imponendo che la somma delle probabilità su una riga dia il numero di società del
# fondo, e su una colonna il numero di fondi della società.
#
# Le società possedute dallo stesso numero di fondi hanno la stessa y: il calcolo si fa per gruppi di colonne.
# Prima si tolgono i casi senza incertezza (un fondo senza società, una società posseduta da tutti i fondi rimasti,
# e così via finché ce ne sono): per quelli la probabilità è 0 o 1.
#
# B: matrice 0/1 fondi x società. Rende: P (fondi x gruppi), group (gruppo di ogni colonna), count (colonne per
# gruppo), iterations, error (scarto massimo tra i gradi attesi e quelli veri, relativo).
# ----------------------------------------------------------------------------------------------------------------------
na1_bicm <- function(B, tol = 1e-10, max_iter = 200000L) {
  B <- (B > 0) * 1
  n <- nrow(B)
  u_col <- as.integer(colSums(B))
  key <- sort(unique(u_col))
  group <- match(u_col, key)
  count <- as.numeric(tabulate(group, nbins = length(key)))
  G <- length(key)
  d <- as.numeric(rowSums(B))                       # società ancora da spiegare per ogni fondo
  u <- as.numeric(key)                              # fondi ancora da spiegare per una colonna di ogni gruppo
  P <- matrix(NA_real_, n, G, dimnames = list(rownames(B), NULL))
  rows <- rep(TRUE, n)
  cols <- rep(TRUE, G)
  repeat {
    changed <- FALSE
    live_cols <- sum(count[cols])
    for (a in which(rows)) {
      if (d[a] <= 0) {                              # non possiede nessuna delle società rimaste
        P[a, cols] <- 0; rows[a] <- FALSE; changed <- TRUE
      } else if (d[a] >= live_cols) {               # le possiede tutte
        P[a, cols] <- 1; rows[a] <- FALSE; u[cols] <- u[cols] - 1; changed <- TRUE
      }
    }
    live_rows <- sum(rows)
    for (g in which(cols)) {
      if (u[g] <= 0) {
        P[rows, g] <- 0; cols[g] <- FALSE; changed <- TRUE
      } else if (u[g] >= live_rows) {
        P[rows, g] <- 1; cols[g] <- FALSE; d[rows] <- d[rows] - count[g]; changed <- TRUE
      }
    }
    if (!changed) break
  }
  iter <- 0L
  err <- 0
  if (any(rows) && any(cols)) {
    ra <- which(rows); cg <- which(cols)
    dd <- d[ra]; uu <- u[cg]; cc <- count[cg]
    L <- sum(dd)
    x <- dd / sqrt(L)
    y <- uu / sqrt(L)
    repeat {
      iter <- iter + 1L
      XY <- outer(x, y)
      x <- dd / as.vector((1 / (1 + XY)) %*% (cc * y))
      XY <- outer(x, y)
      y <- uu / as.vector(crossprod(1 / (1 + XY), x))
      Q <- outer(x, y); Q <- Q / (1 + Q)
      err <- max(abs(as.vector(Q %*% cc) - dd) / dd, abs(colSums(Q) - uu) / uu)
      if (err < tol) break
      if (iter >= max_iter) stop("il modello casuale non converge (scarto ", signif(err, 3), " dopo ", iter, " passi)")
    }
    P[ra, cg] <- Q
  }
  if (anyNA(P)) stop("modello casuale incompleto")
  list(P = P, group = group, count = count, iterations = iter, error = err)
}

# Probabilità che una somma di binomiali indipendenti arrivi almeno a v. counts e probs: una binomiale per gruppo.
# La distribuzione esatta si ottiene dalla funzione caratteristica con una trasformata di Fourier; il calcolo si
# ferma a media + 12 scarti + 30, oltre cui la probabilità è sotto 1e-19 (disuguaglianza di Bernstein): lì rende 0.
# L'errore numerico è dell'ordine di 1e-13: sotto 1e-12 il valore va letto come "meno di 1e-12".
na1_tail <- function(counts, probs, v) {
  keep <- counts > 0 & probs > 0
  counts <- counts[keep]; probs <- probs[keep]
  sure <- probs >= 1
  v <- v - sum(counts[sure])
  counts <- counts[!sure]; probs <- probs[!sure]
  if (v <= 0) return(1)
  if (!length(counts) || v > sum(counts)) return(0)
  mu <- sum(counts * probs)
  s <- sqrt(sum(counts * probs * (1 - probs)))
  top <- ceiling(mu + 12 * s + 30)
  if (v > top) return(0)
  L <- nextn(min(sum(counts), top) + 2, 2)
  t <- 2 * pi * (0:(L - 1)) / L
  z <- complex(real = cos(t), imaginary = sin(t))
  phi <- rep(1 + 0i, L)
  for (g in seq_along(counts)) phi <- phi * (1 - probs[g] + probs[g] * z)^counts[g]
  pmf <- Re(fft(phi)) / L
  pmf[pmf < 0] <- 0
  min(1, sum(pmf[(v + 1):L]))
}

# Legami confermati. Per ogni coppia di fondi: società in comune (shared), quante ne darebbe il modello casuale
# (expected), probabilità di averne almeno tante (p). Un legame è confermato quando p supera la prova di
# Benjamini-Hochberg al livello alpha su tutte le coppie: tra i legami confermati, in media al più alpha sono falsi.
na1_validate <- function(B, fit = na1_bicm(B), alpha = 0.01) {
  B <- (B > 0) * 1
  n <- nrow(B)
  V <- tcrossprod(B)
  ix <- which(upper.tri(V), arr.ind = TRUE)
  ix <- ix[order(ix[, 1], ix[, 2]), , drop = FALSE]
  out <- data.table(a = rownames(B)[ix[, 1]], b = rownames(B)[ix[, 2]], shared = as.integer(V[ix]), expected = NA_real_, p = NA_real_)
  for (r in seq_len(nrow(ix))) {
    q <- fit$P[ix[r, 1], ] * fit$P[ix[r, 2], ]
    set(out, r, "expected", sum(fit$count * q))
    set(out, r, "p", na1_tail(fit$count, q, out$shared[r]))
  }
  out[, keep := if (.N) p.adjust(p, method = "BH") <= alpha else logical(0)]
  out[]
}

# La stessa prova su reti estratte dal modello casuale: in ogni rete nessun legame è vero, quindi i legami
# confermati dicono quanto spesso la prova sbaglia. Rende i legami confermati in ogni estrazione.
na1_placebo <- function(fit, funds, alpha = 0.01, runs = 20L, seed = 1L) {
  set.seed(seed)
  Pfull <- fit$P[, fit$group, drop = FALSE]
  vapply(seq_len(runs), function(i) {
    X <- matrix(as.numeric(runif(length(Pfull)) < Pfull), nrow = nrow(Pfull), dimnames = list(funds, NULL))
    sum(na1_validate(X, alpha = alpha)$keep)
  }, numeric(1))
}

# Famiglie di fondi: comunità (Louvain, seme fisso) della rete dei legami confermati, pesati con la sovrapposizione.
# Numerate dalla più grande; i fondi senza legami confermati stanno nella famiglia 0.
# Rende: g (la rete), family (per fondo), modularity, degree, strength.
na1_families <- function(pairs, O, funds, seed = 1L) {
  K <- pairs[keep == TRUE]
  K[, weight := O[cbind(match(a, funds), match(b, funds))]]
  K <- K[weight > 0]
  g <- graph_from_data_frame(K[, .(a, b, weight)], directed = FALSE, vertices = data.table(name = funds))
  fam <- setNames(rep(0L, length(funds)), funds)
  mod <- NA_real_
  if (ecount(g) > 0L) {
    set.seed(seed)
    cl <- cluster_louvain(g, weights = E(g)$weight)
    mem <- membership(cl)
    deg <- degree(g)
    size <- table(mem[deg > 0])
    first <- tapply(names(mem)[deg > 0], mem[deg > 0], min)
    ord <- names(size)[order(-as.integer(size), first[names(size)])]
    fam[deg > 0] <- match(as.character(mem[deg > 0]), ord)
    mod <- modularity(g, mem, weights = E(g)$weight)
  }
  list(g = g, family = fam, modularity = mod, degree = setNames(as.integer(degree(g)), funds),
       strength = setNames(if (ecount(g)) as.numeric(strength(g, weights = E(g)$weight)) else rep(0, length(funds)), funds))
}

# ----------------------------------------------------------------------------------------------------------------------
# Affollamento: quanti fondi possiedono ogni società e quanta parte dei soldi di tutti i fondi ci sta dentro.
#   held   dollari della società posseduti dall'insieme dei fondi (somma di patrimonio x peso)
#   share  held diviso i dollari investiti in società da tutti i fondi
# ----------------------------------------------------------------------------------------------------------------------
na1_crowding <- function(W, A) {
  held <- as.vector(crossprod(W, A))
  data.table(issuer = colnames(W), funds = as.integer(colSums(W > 0)), held = held, share = if (sum(held) > 0) held / sum(held) else 0)
}

# Grandezza relativa delle società. Un fondo che compra tutto un mercato in proporzione al valore delle azioni in
# circolazione dà, con i suoi pesi, la grandezza relativa di ogni società di quel mercato. `sticks` elenca i fondi
# di questo tipo in ordine di preferenza; `base` è quello che copre tutti i mercati e dà l'unità di misura (peso 1 =
# tutto il mercato mondiale). I pesi degli altri sono riportati all'unità di `base` con il rapporto mediano sulle
# società che hanno in comune, tra quelle con un peso in `base` sopra la mediana (le piccole sono le meno precise).
# Rende: size (per società, NA dove nessun fondo di misura la possiede), scale (per fondo di misura), from.
na1_sizes <- function(W, sticks, base) {
  if (!base %in% rownames(W)) stop("manca il fondo di misura ", base)
  sticks <- unique(c(intersect(sticks, rownames(W)), base))
  wb <- W[base, ] / sum(W[base, ])
  scale <- setNames(rep(NA_real_, length(sticks)), sticks)
  size <- rep(NA_real_, ncol(W))
  from <- rep(NA_character_, ncol(W))
  for (s in sticks) {
    ws <- W[s, ] / sum(W[s, ])
    if (s == base) {
      scale[s] <- 1
    } else {
      both <- which(ws > 0 & wb > 0)
      if (length(both) < 20L) next                   # troppo poche società in comune per riportare l'unità
      big <- both[wb[both] >= median(wb[both])]
      scale[s] <- median(ws[big] / wb[big])
    }
    fill <- which(is.na(size) & ws > 0)
    size[fill] <- ws[fill] / scale[s]
    from[fill] <- s
  }
  list(size = setNames(size, colnames(W)), scale = scale, from = setNames(from, colnames(W)))
}

# ----------------------------------------------------------------------------------------------------------------------
# Vendite forzate. Un fondo che deve restituire una quota f del patrimonio vende una fetta f di ogni titolo (un
# fondo indicizzato non sceglie che cosa vendere). La vendita di una società, divisa per il valore di tutte le sue
# azioni in circolazione, è la quota del flottante messa in vendita; il prezzo scende di M volte quella quota.
#
#   R[k, j] = A_j * somma_i W[k, i] W[j, i] / size_i
#
# è la perdita del fondo k (in quota del suo patrimonio) quando il fondo j vende, a meno del fattore f * M / C, dove
# C è il valore in dollari di tutto il mercato (l'unità di `size`). Le società senza una grandezza non entrano: la
# quota di ogni fondo coperta dal calcolo è in `covered`.
#   system[j]      perdita del dollaro medio degli ALTRI fondi quando vende j        (quanto pesa j sugli altri)
#   exposed[k]     perdita di k quando vendono tutti gli altri                        (quanto k dipende dagli altri)
#   own[k]         perdita di k per le sue stesse vendite
#   all            perdita del dollaro medio quando vendono tutti (comprese le proprie vendite)
# ----------------------------------------------------------------------------------------------------------------------
na1_pressure <- function(W, A, size) {
  ok <- is.finite(size) & size > 0
  Wk <- W[, ok, drop = FALSE]
  S <- sweep(Wk, 2, size[ok], "/")
  R <- tcrossprod(Wk, S) * rep(A, each = nrow(W))    # R[k, j] = A_j * somma_i W[k,i] W[j,i] / size_i
  dimnames(R) <- list(rownames(W), rownames(W))
  n <- nrow(W)
  off <- R; diag(off) <- 0
  system <- vapply(seq_len(n), function(j) { o <- setdiff(seq_len(n), j); if (length(o)) sum(A[o] * off[o, j]) / sum(A[o]) else 0 }, numeric(1))
  list(R = R, covered = setNames(ifelse(rowSums(W) > 0, rowSums(Wk) / rowSums(W), NA_real_), rownames(W)),
       system = setNames(system, rownames(W)), exposed = setNames(rowSums(off), rownames(W)), own = setNames(diag(R), rownames(W)),
       all = sum(A * rowSums(R)) / sum(A))
}

# Perdita di un portafoglio qualunque (pesi x sulle società, somma al più 1) quando vende il fondo j, nella stessa
# unità di R: A_j * somma_i x_i W[j, i] / size_i. Rende un valore per fondo.
na1_pressure_on <- function(x, W, A, size) {
  ok <- is.finite(size) & size > 0
  as.vector(W[, ok, drop = FALSE] %*% (x[ok] / size[ok])) * A
}
