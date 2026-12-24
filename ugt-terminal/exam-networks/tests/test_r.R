# Prova degli script R su dati costruiti a mano con una struttura nota: tre catene di testate che pubblicano
# gli stessi testi, testi d'agenzia sparsi a caso e coppie casuali di rumore. La rete validata deve contenere
# tutti e soli i legami dentro le catene, le comunità devono essere le tre catene, il modello nullo non deve
# validare nulla. Uso: Rscript tests/test_r.R (dalla cartella del servizio).

suppressPackageStartupMessages({ library(data.table); library(jsonlite) })
set.seed(42)
root <- normalizePath(".")
work <- file.path(tempdir(), "na4")
dir.create(file.path(work, "days"), recursive = TRUE, showWarnings = FALSE)

chains <- list(A = paste0("a", 1:6, ".example"), B = paste0("b", 1:5, ".example"), C = paste0("c", 1:4, ".example"))
alone <- paste0("i", 1:15, ".example")
all_sites <- c(unlist(chains), alone)
days <- sprintf("2026-01-%02d", 1:6)

for (d in days) {
  groups <- list(); members <- list(); g <- 0L
  add <- function(sites, wire = "", signed = character(0)) {
    g <<- g + 1L
    gid <- paste0(d, "-", g)
    groups[[g]] <<- data.table(gid = gid, n_sites = length(sites), wire = wire, fin = as.integer(g %% 4 == 0), lang = "en",
                               start = round(runif(1, 0, 23), 2), title = paste("Testo", g, "del", d))
    lag <- c(0, round(runif(length(sites) - 1, 0.1, 10), 2))
    dec <- as.integer(runif(length(sites)) < 0.6)
    members[[g]] <<- data.table(gid = gid, site = sites, t = round(runif(length(sites), 0, 30), 3), declared = dec,
                                signed = ifelse(sites %in% signed, wire, ""), lag = lag, g_title = g, g_opening = g)
  }
  for (k in 1:12) add(sample(chains$A, sample(5:6, 1)))
  for (k in 1:12) add(sample(chains$B, sample(4:5, 1)))
  for (k in 1:12) add(sample(chains$C, sample(3:4, 1)))
  for (k in 1:8) { s <- sample(all_sites, 6); add(s, "AP", s[1:3]) }
  for (k in 1:4) { s <- sample(all_sites, 4); add(s, "Reuters", s[1:2]) }
  for (k in 1:20) add(sample(all_sites, 2))
  G <- rbindlist(groups); M <- rbindlist(members)
  S <- data.table(site = all_sites, outlet = toupper(sub("\\.example$", "", all_sites)), articles = 40L, fin_articles = 5L)
  S[M[, .N, by = site], in_groups := i.N, on = "site"]
  S[is.na(in_groups), in_groups := 0L]
  S[, fin_in_groups := pmin(in_groups, 2L)]
  C <- data.table(site = sample(all_sites, 5), brand = c("Reuters", "Reuters", "Financial Times", "WSJ", "Bloomberg"), n = 1:5, n_fin = c(1L, 0L, 1L, 2L, 0L))
  w <- function(x, kind) fwrite(x, file.path(work, "days", paste0(d, ".", kind, ".csv.gz")), compress = "gzip")
  w(G, "groups"); w(M, "members"); w(S, "sites"); w(C, "cites")
}
writeLines(toJSON(list(days = days), auto_unbox = FALSE), file.path(work, "outlets_days.json"))

rscript <- file.path(R.home("bin"), "Rscript")
setwd(file.path(root, "r"))
status <- system2(rscript, c("na4_outlets.R", shQuote(work)), stdout = FALSE, stderr = "")
stopifnot("lo script na4_outlets.R è terminato con un errore" = status == 0)
setwd(root)
r <- fromJSON(file.path(work, "outlets_r.json"), simplifyVector = FALSE)

chain_of <- unlist(lapply(names(chains), function(k) setNames(rep(k, length(chains[[k]])), chains[[k]])))
comm <- fread(file.path(work, "communities.csv"))
inside <- sum(sapply(chains, function(x) choose(length(x), 2)))
check <- function(what, ok) { cat(if (ok) "ok   " else "FAIL ", what, "\n", sep = ""); if (!ok) quit(status = 1) }

cat("legami validati:", r$net$edges, "attesi:", inside, "| testate nella rete fuori dalle catene:", sum(!(comm$site %in% names(chain_of))), "\n")
check("tutti i legami dentro le catene sono validati, nessun altro", r$net$edges == inside && all(comm$site %in% names(chain_of)))
check("le comunità sono le tre catene", {
  m <- merge(comm, data.table(site = names(chain_of), chain = chain_of), by = "site")
  nrow(m) == length(chain_of) && uniqueN(m$comm) == 3L && all(m[, uniqueN(chain), by = comm]$V1 == 1L)
})
check("il modello nullo non valida legami", r$null_links$links == 0)
check("le agenzie raggiungono le testate", r$wires[[1]]$wire == "AP" && r$wires[[1]]$outlets >= 20)
check("statistiche descrittive coerenti", r$desc$n_days == 6 && r$desc$sites == length(all_sites) && r$desc$groups == 6 * 68)
check("una voce per i testi di una catena", {
  s <- rbindlist(lapply(r$stories, function(x) data.table(n = x$n_sites, v = x$voices, wire = x$wire)))
  all(s[wire == "" & n >= 3]$v == 1L)
})
check("figure con coordinate tra 0 e 1", all(sapply(r$fig1$nodes, function(n) n$x >= 0 && n$x <= 1 && n$y >= 0 && n$y <= 1)) &&
        length(r$fig3$nodes) == length(chain_of))
check("varianti di robustezza calcolate", length(r$variants) >= 6 && all(sapply(r$variants, function(v) is.numeric(v$rho_sites))))
cat("prove R superate\n")
