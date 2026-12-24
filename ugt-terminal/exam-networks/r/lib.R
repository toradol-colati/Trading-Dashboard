# Funzioni comuni agli script di rete (igraph). Ogni script legge tabelle scritte dai passi in Python,
# calcola reti e misure e scrive un file JSON di risultati: nessuno script scarica dati o scrive altrove.

suppressPackageStartupMessages({
  library(data.table)
  library(igraph)
  library(jsonlite)
})
options(warn = 1, scipen = 999, stringsAsFactors = FALSE)
setDTthreads(2L)
# i testi sono in UTF-8 anche dove il sistema parte senza lingua impostata
for (loc in c("C.UTF-8", "en_US.UTF-8")) if (!identical(suppressWarnings(Sys.setlocale("LC_CTYPE", loc)), "")) break

xn_log <- function(...) cat(format(Sys.time(), "%H:%M:%S", tz = "UTC"), " ", ..., "\n", sep = "")

# Scrittura atomica: il file compare solo quando è completo. NA, NaN e infiniti diventano null.
xn_write_json <- function(x, path) {
  tmp <- paste0(path, ".tmp")
  con <- file(tmp, open = "wb")
  writeLines(enc2utf8(as.character(toJSON(x, auto_unbox = TRUE, null = "null", na = "null", digits = I(8), dataframe = "rows"))),
             con, useBytes = TRUE)
  close(con)
  if (!file.rename(tmp, path)) stop("impossibile scrivere ", path)
  invisible(path)
}

# Tabella compressa scritta da Python (csv.gz). I campi vuoti di testo tornano stringhe vuote.
xn_read_gz <- function(path, cols) {
  x <- fread(cmd = paste("gzip -dc", shQuote(path)), encoding = "UTF-8", showProgress = FALSE, colClasses = cols, na.strings = "")
  for (j in names(x)) if (is.character(x[[j]])) set(x, which(is.na(x[[j]])), j, "")
  x
}

# Coordinate portate in [0, 1] su ogni asse. Con molti nodi, i pochi che l'algoritmo spinge molto lontano sono
# riportati al bordo (2° e 98° percentile), così non schiacciano tutti gli altri in un angolo.
xn_unit <- function(xy, trim = 0.02) {
  for (k in 1:2) {
    v <- xy[, k]
    if (length(v) >= 30L && trim > 0) {
      q <- quantile(v, c(trim, 1 - trim), names = FALSE)
      v <- pmin(pmax(v, q[1]), q[2])
    }
    r <- range(v)
    xy[, k] <- if (diff(r) > 0) (v - r[1]) / diff(r) else 0.5
  }
  xy
}

# Disposizione di una rete: Fruchterman-Reingold con seme fisso, coordinate in [0, 1].
xn_layout <- function(g, seed = 1L, weights = NULL, niter = 600L) {
  n <- vcount(g)
  if (n == 0L) return(matrix(numeric(0), ncol = 2))
  if (n == 1L) return(matrix(c(0.5, 0.5), ncol = 2))
  set.seed(seed)
  xn_unit(layout_with_fr(g, weights = weights, niter = niter))
}

# Disposizione a riquadri: ogni gruppo di nodi è disposto per conto suo dentro un riquadro di una griglia, così i
# gruppi non si sovrappongono e i legami tra gruppi restano visibili. grp: gruppo di ogni nodo, nell'ordine dei
# nodi; groups: ordine dei gruppi nella griglia (per righe, dall'alto); wattr: attributo dei legami usato come peso.
# Rende le coordinate e, per ogni gruppo, il punto in alto al centro del riquadro (per la didascalia).
xn_layout_cells <- function(g, grp, groups = unique(grp), ncol = NULL, seed = 1L, wattr = NULL, pad = 0.14) {
  k <- length(groups)
  if (is.null(ncol)) ncol <- max(1L, ceiling(sqrt(k * 5 / 3)))
  nrow <- ceiling(k / ncol)
  xy <- matrix(0.5, vcount(g), 2)
  caps <- matrix(NA_real_, k, 2)
  for (i in seq_len(k)) {
    idx <- which(grp == groups[i])
    x0 <- ((i - 1L) %% ncol) / ncol
    y0 <- 1 - ((i - 1L) %/% ncol + 1) / nrow
    caps[i, ] <- c(x0 + 0.5 / ncol, y0 + (1 - 0.3 * pad) / nrow)
    if (!length(idx)) next
    sub <- induced_subgraph(g, idx)
    w <- if (is.null(wattr) || ecount(sub) == 0L) NULL else edge_attr(sub, wattr)
    l <- xn_layout(sub, seed = seed + i, weights = w)
    xy[idx, 1] <- x0 + (pad + (1 - 2 * pad) * l[, 1]) / ncol
    xy[idx, 2] <- y0 + (pad + (1 - 2.4 * pad) * l[, 2]) / nrow
  }
  list(xy = xy, captions = caps)
}

# Disposizione di una rete in cui molti nodi non hanno legami. Le componenti con legami stanno affiancate nella
# fascia alta, le più numerose a sinistra, ognuna disposta per conto suo e larga quanto la radice dei suoi nodi; i
# nodi senza legami stanno in fila nella fascia bassa, i più grandi a sinistra. size: grandezza dei nodi, nell'ordine
# dei nodi; wattr: attributo dei legami usato come peso. Rende le coordinate, i nodi senza legami e il punto sopra
# la loro fila (per la didascalia).
xn_layout_linked <- function(g, size = rep(1, vcount(g)), seed = 1L, wattr = NULL, per_row = 24L, row_h = 0.09, pad = 0.07) {
  n <- vcount(g)
  xy <- matrix(0.5, n, 2)
  if (n == 0L) return(list(xy = xy, lone = integer(0), caption = c(NA_real_, NA_real_)))
  cp <- components(g)
  lone <- which(cp$csize[cp$membership] == 1L)
  lone <- lone[order(-size[lone], lone)]
  rows <- ceiling(length(lone) / per_row)
  base <- if (rows) rows * row_h + 0.07 else 0                      # altezza della fascia bassa, didascalia compresa
  ids <- which(cp$csize >= 2L)
  ids <- ids[order(-cp$csize[ids], ids)]
  if (length(ids)) {
    wd <- sqrt(cp$csize[ids])
    wd <- wd / sum(wd)
    x0 <- c(0, cumsum(wd))[seq_along(ids)]
    for (i in seq_along(ids)) {
      idx <- which(cp$membership == ids[i])
      if (length(idx) == 2L) {
        l <- matrix(c(0.5, 0.5, 0.62, 0.38), ncol = 2)              # due nodi: un legame corto, in verticale
      } else {
        sub <- induced_subgraph(g, idx)
        l <- xn_layout(sub, seed = seed + i, weights = if (is.null(wattr)) NULL else edge_attr(sub, wattr))
      }
      xy[idx, 1] <- x0[i] + wd[i] * (pad + (1 - 2 * pad) * l[, 1])
      xy[idx, 2] <- base + (1 - base) * (pad + (1 - 2 * pad) * l[, 2])
    }
  }
  for (k in seq_along(lone)) {
    r <- (k - 1L) %/% per_row
    m <- min(per_row, length(lone) - r * per_row)
    xy[lone[k], ] <- c(((k - 1L) %% per_row + 0.5) / m, (rows - r - 0.5) * row_h)
  }
  list(xy = xy, lone = lone, caption = if (rows) c(0.5, rows * row_h + 0.02) else c(NA_real_, NA_real_))
}

# Larghezza diviso altezza dell'area in cui la pagina disegna una rete (1000 x 600 meno i margini).
XN_ASPECT <- 928 / 528

# Disposizione per una rete fatta di una parte grande e di molte piccole (i legami tra società). Le parti grandi
# stanno a sinistra, affiancate e larghe secondo la radice dei loro nodi, disposte con Kamada-Kawai: i nodi restano
# a distanze regolari anche dove i legami sono fitti, così i nomi si leggono; l'asse lungo di ogni parte è messo
# lungo il lato lungo del suo spazio. Le parti piccole (fino a `small` nodi, nodi soli compresi) stanno in una
# griglia stretta a destra, per righe dall'alto, le più grandi per prime. Senza parti grandi la griglia occupa tutta
# la figura. Rende le coordinate e la larghezza della griglia (side: 0 se non c'è, 1 se è tutta la figura).
xn_layout_packed <- function(g, seed = 1L, small = 6L, col_w = 0.075, per_col = 7L, pad = 0.06) {
  n <- vcount(g)
  xy <- matrix(0.5, n, 2)
  if (n == 0L) return(list(xy = xy, side = 0))
  cp <- components(g)
  big <- which(cp$csize > small)
  big <- big[order(-cp$csize[big], big)]
  few <- which(cp$csize <= small)
  few <- few[order(-cp$csize[few], few)]
  k <- length(few)
  if (length(big)) {
    ncol <- min(ceiling(k / per_col), floor(0.4 / col_w))           # la griglia non supera i quattro decimi della figura
    side <- ncol * col_w
  } else {
    ncol <- max(1L, ceiling(sqrt(k * XN_ASPECT)))
    side <- 1
  }
  if (k) {
    nrow <- ceiling(k / ncol)
    cw <- side / ncol
    ch <- min(1 / nrow, 1.6 * cw * XN_ASPECT)                       # un riquadro non è mai molto più alto che largo
    for (i in seq_len(k)) {
      idx <- which(cp$membership == few[i])
      if (length(idx) == 1L) {
        l <- matrix(c(0.5, 0.5), ncol = 2)
      } else if (length(idx) == 2L) {
        l <- matrix(c(0.5, 0.5, 0.7, 0.3), ncol = 2)                # due nodi: un legame corto, in verticale
      } else {
        l <- 0.2 + 0.6 * xn_layout(induced_subgraph(g, idx), seed = seed + i)
      }
      xy[idx, 1] <- 1 - side + ((i - 1L) %% ncol + l[, 1]) * cw
      xy[idx, 2] <- 1 - ((i - 1L) %/% ncol + 1 - l[, 2]) * ch
    }
  }
  if (length(big)) {
    wd <- sqrt(cp$csize[big])
    wd <- (1 - side) * wd / sum(wd)
    x0 <- c(0, cumsum(wd))[seq_along(big)]
    for (i in seq_along(big)) {
      idx <- which(cp$membership == big[i])
      set.seed(seed + i)
      l <- prcomp(layout_with_kk(induced_subgraph(g, idx), weights = NA))$x
      if (wd[i] * XN_ASPECT < 1) l <- l[, 2:1, drop = FALSE]        # spazio più alto che largo: asse lungo in verticale
      l <- xn_unit(l, trim = 0)
      xy[idx, 1] <- x0[i] + wd[i] * (pad + (1 - 2 * pad) * l[, 1])
      xy[idx, 2] <- pad + (1 - 2 * pad) * l[, 2]
    }
  }
  list(xy = xy, side = side)
}

# Disposizione ad anello per una rete tra pochi centri (agenzie) e molte foglie (testate). I centri stanno su un
# anello, ordinati in modo che due centri con molte foglie in comune siano vicini; una foglia servita da un solo
# centro sta fuori dall'anello, accanto al suo centro; una foglia servita da più centri sta dentro, nel baricentro
# dei suoi centri pesato con la radice del peso. E: data.table con colonne hub, leaf, w. Rende id, x, y.
xn_layout_hubs <- function(E, seed = 1L) {
  E <- as.data.table(E)[, .(w = sum(w)), by = .(hub, leaf)]
  hubs <- unique(E$hub)
  leaves <- unique(E$leaf)
  h <- length(hubs)
  ord <- hubs
  if (h >= 3L) {
    A <- (as.matrix(table(factor(E$hub, hubs), factor(E$leaf, leaves))) > 0) * 1
    S <- A %*% t(A)
    d <- diag(S)
    J <- S / pmax(outer(d, d, "+") - S, 1)
    ord <- hubs[hclust(as.dist(1 - J), method = "average")$order]
  }
  ang <- setNames(pi / 2 - 2 * pi * (seq_len(h) - 1) / max(h, 1L), ord)
  R <- 0.29
  H <- data.table(hub = ord, hx = 0.5 + R * cos(ang), hy = 0.5 + R * sin(ang), ang = ang)
  E <- merge(E, H, by = "hub")
  E[, k := .N, by = leaf]
  # foglie di un solo centro: a ventaglio fuori dall'anello, le più pesanti al centro del ventaglio, su due file
  one <- E[k == 1L][order(hub, -w)]
  span <- 0.40 * 2 * pi / max(h, 1L)
  one[, i := seq_len(.N), by = hub]
  one[, m := .N, by = hub]
  one[, off := ifelse(m == 1L, 0, ((i %/% 2) * ifelse(i %% 2 == 0, 1, -1)) / pmax(1, (m %/% 2)) * span)]
  one[, rad := ifelse(m > 5L & (i %/% 2) %% 2 == 1, 0.47, 0.41)]
  one[, `:=`(x = 0.5 + rad * cos(ang + off), y = 0.5 + rad * sin(ang + off))]
  # foglie di più centri: baricentro pesato, un po' verso il centro, poi allontanate tra loro quanto basta
  many <- E[k >= 2L, .(x = sum(sqrt(w) * hx) / sum(sqrt(w)), y = sum(sqrt(w) * hy) / sum(sqrt(w))), by = leaf]
  if (nrow(many)) {
    set.seed(seed)
    many[, `:=`(x = 0.5 + 0.82 * (x - 0.5) + runif(.N, -0.004, 0.004), y = 0.5 + 0.82 * (y - 0.5) + runif(.N, -0.004, 0.004))]
    dmin <- 0.024
    px <- many$x
    py <- many$y
    fx <- c(H$hx, one$x)
    fy <- c(H$hy, one$y)
    for (it in seq_len(80L)) {
      ax <- c(px, fx)
      ay <- c(py, fy)
      dx <- outer(px, ax, "-")
      dy <- outer(py, ay, "-")
      # sull'asse verticale la tela è più corta (5:3): le distanze verticali contano di più
      dist <- sqrt(dx^2 + (dy * 0.6)^2)
      dist[cbind(seq_along(px), seq_along(px))] <- Inf
      push <- pmax(dmin - dist, 0) / pmax(dist, 1e-6)
      if (!any(push > 0)) break
      px <- px + 0.5 * rowSums(push * dx)
      py <- py + 0.5 * rowSums(push * dy)
    }
    many[, `:=`(x = pmin(pmax(px, 0.02), 0.98), y = pmin(pmax(py, 0.02), 0.98))]
  }
  rbind(H[, .(id = hub, x = hx, y = hy)], one[, .(id = leaf, x, y)], many[, .(id = leaf, x, y)])
}

# Correlazione per ranghi, NA se i dati non bastano.
xn_spearman <- function(x, y) {
  ok <- is.finite(x) & is.finite(y)
  if (sum(ok) < 3L || length(unique(x[ok])) < 2L || length(unique(y[ok])) < 2L) return(NA_real_)
  suppressWarnings(cor(x[ok], y[ok], method = "spearman"))
}

# Informazione mutua normalizzata tra due partizioni degli stessi nodi (vettori con nome).
xn_nmi <- function(a, b) {
  common <- intersect(names(a), names(b))
  if (length(common) < 3L) return(NA_real_)
  compare(as.integer(factor(a[common])), as.integer(factor(b[common])), method = "nmi")
}

# Dominio registrato approssimato: gli ultimi due pezzi del nome, tre per i suffissi a due livelli più comuni.
xn_base_domain <- function(site) {
  parts <- strsplit(site, ".", fixed = TRUE)
  two <- c("co.uk", "com.au", "co.nz", "co.za", "com.br", "co.in", "com.ng", "co.jp", "com.mx", "com.ar", "org.uk", "net.au", "com.tr", "com.pk",
           "com.ph", "com.sg", "com.my", "co.ke", "com.gh", "ac.uk", "gov.uk", "com.cn", "com.hk", "co.kr", "com.tw", "co.id", "com.eg", "com.sa")
  vapply(parts, function(p) {
    n <- length(p)
    if (n <= 2L) return(paste(p, collapse = "."))
    if (paste(p[(n - 1L):n], collapse = ".") %in% two) paste(p[(n - 2L):n], collapse = ".") else paste(p[(n - 1L):n], collapse = ".")
  }, character(1))
}
