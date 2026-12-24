# Prova delle misure sulla rete dei legami di NA 2, su reti scritte a mano con i risultati calcolati a mano.
# Uso: Rscript tests/test_na2.R (dalla cartella del servizio).

root <- normalizePath(".")
setwd(file.path(root, "r"))
source("lib.R")
source("na2_lib.R")
setwd(root)

check <- function(what, ok) { cat(if (isTRUE(ok)) "ok   " else "FAIL ", what, "\n", sep = ""); if (!isTRUE(ok)) quit(status = 1) }
near <- function(a, b, tol = 1e-8) isTRUE(all.equal(unname(a), unname(b), tolerance = tol))

# ----------------------------------------------------------------------------------------------------------------------
# tabella dei legami e reti
# ----------------------------------------------------------------------------------------------------------------------
raw <- data.table(source = c("A", "A", "A", "B", "B", "C", "A", "D", "E", ""), target = c("B", "B", "C", "A", "C", "C", "B", "A", "A", "A"),
                  kind = c("competitor", "customer", "supplier", "competitor", "customer", "customer", "competitor", "friend", "customer", "customer"))
L <- na2_links(raw)
check("via la riga ripetuta, la società con se stessa, il tipo sconosciuto, la riga senza nome", nrow(L) == 6L)
g <- na2_graph(L, kinds = "competitor")
check("rete dei concorrenti: A e B si nominano a vicenda, gli altri nodi restano senza archi", ecount(g) == 2L && vcount(g) == 4L)
tg <- na2_ties(L)
w <- setNames(E(tg)$weight, apply(ends(tg, E(tg)), 1, paste, collapse = "-"))
check("contatti: tra A e B tre dichiarazioni, una sola tra le altre coppie", near(w[["A-B"]], 3) && near(w[["A-C"]], 1) && near(w[["B-C"]], 1) && near(w[["A-E"]], 1) && ecount(tg) == 4L)

named <- na2_named(L)
check("tre società nominate come clienti, ognuna da una sola: a parità, in ordine di nome",
      identical(named[kind == "customer", id], c("A", "B", "C")) && all(named[kind == "customer", n] == 1L))
L2 <- na2_links(data.table(source = c("A", "B", "C", "A"), target = c("X", "X", "X", "Y"), kind = "customer"))
n2 <- na2_named(L2)
check("X è nominata come cliente da tre società, Y da una", identical(n2$id, c("X", "Y")) && identical(n2$n, c(3L, 1L)))

# ----------------------------------------------------------------------------------------------------------------------
# reciprocità
# ----------------------------------------------------------------------------------------------------------------------
r <- na2_reciprocity(L, c("A", "B", "C"), "competitor")
check("due dichiarazioni di concorrenza tra società che scrivono, tutte e due ricambiate", r$links == 2L && r$mutual == 2L && near(r$share, 1))
r0 <- na2_reciprocity(L, c("A"), "competitor")
check("se scrive una società sola non c'è niente da ricambiare", r0$links == 0L && is.na(r0$share))
# anello di venti società in cui ognuna nomina la successiva, più cinque coppie che si nominano a vicenda
ring <- data.table(source = sprintf("n%02d", 1:20), target = sprintf("n%02d", c(2:20, 1)), kind = "competitor")
pairs <- data.table(source = c(sprintf("p%d", 1:5), sprintf("q%d", 1:5)), target = c(sprintf("q%d", 1:5), sprintf("p%d", 1:5)), kind = "competitor")
R <- na2_links(rbind(ring, pairs))
rr <- na2_reciprocity(R, unique(c(R$source, R$target)), "competitor", runs = 100L, seed = 2L)
check("dieci dichiarazioni ricambiate su trenta", rr$links == 30L && rr$mutual == 10L && near(rr$share, 1 / 3))
check("molte più di quante ne danno reti casuali con gli stessi gradi", rr$null_mean < 0.1 && rr$z > 3)
# una società che non è tra quelle che scrivono non conta, nemmeno come nominata
rf <- na2_reciprocity(R, setdiff(unique(c(R$source, R$target)), "q1"), "competitor", runs = 0L)
check("tolta una società, le sue due dichiarazioni spariscono dal conto", rf$links == 28L && rf$mutual == 8L)

# ----------------------------------------------------------------------------------------------------------------------
# conferme tra due bilanci
# ----------------------------------------------------------------------------------------------------------------------
C <- na2_links(data.table(source = c("A", "B", "A", "D", "C"), target = c("B", "A", "C", "A", "Z"),
                          kind = c("customer", "supplier", "customer", "supplier", "customer")))
cf <- na2_confirmed(C, c("A", "B", "C", "D"))
check("A dice che B e C sono clienti: B conferma, C no; Z non scrive e non conta", cf$customer$said == 2L && cf$customer$confirmed == 1L)
check("B e D dicono che A è un fornitore: A conferma B, non D", cf$supplier$said == 2L && cf$supplier$confirmed == 1L)

# ----------------------------------------------------------------------------------------------------------------------
# comunità e settori
# ----------------------------------------------------------------------------------------------------------------------
clique <- function(ids) { p <- t(combn(ids, 2)); data.table(source = p[, 1], target = p[, 2], kind = "competitor") }
a <- sprintf("a%d", 1:8)
b <- sprintf("b%d", 1:8)
cc <- sprintf("c%d", 1:8)
K <- na2_links(rbind(clique(a), clique(b), clique(cc), data.table(source = c("a1", "b1"), target = c("b1", "c1"), kind = "supplier")))
tk <- na2_ties(K, c(sort(unique(c(K$source, K$target))), "solo"))
m <- na2_communities(tk, seed = 1L)
check("tre gruppi fitti uniti da un legame: tre comunità, il nodo senza legami non ne ha", length(unique(m)) == 3L && !("solo" %in% names(m)) && length(m) == 24L)
check("ogni gruppo fitto sta in una comunità sola", length(unique(m[a])) == 1L && length(unique(m[b])) == 1L && length(unique(m[cc])) == 1L)
sec <- c(setNames(rep("chimica", 8), a), setNames(rep("banche", 8), b), setNames(rep("software", 8), cc))
sec[["c8"]] <- ""                                                    # una società senza settore non entra nel confronto
sm <- na2_sector_match(tk, m, sec, runs = 50L, seed = 1L)
check("le comunità sono i settori: accordo 1 su 23 società", near(sm$nmi, 1) && sm$nodes == 23L && sm$sectors == 3L)
check("reti casuali con gli stessi gradi non ritrovano i settori", sm$null_mean < 0.5 && sm$z > 3)
mixed <- setNames(rep(c("x", "y"), 12), names(m))
sm2 <- na2_sector_match(tk, m, mixed, runs = 50L, seed = 1L)
check("settori assegnati a caso rispetto ai gruppi: accordo vicino a zero, non distinguibile dal caso", sm2$nmi < 0.05 && abs(sm2$z) < 3)
few <- na2_sector_match(tk, m, sec[1:5], runs = 50L)
check("con meno di dieci società con un settore il confronto non si fa", is.na(few$nmi) && few$runs == 0L)
d <- na2_describe(tk, m, sec)
check("una riga per comunità, con il settore che la riempie", nrow(d) == 3L && all(d$size == 8L) && setequal(d$sector, c("chimica", "banche", "software")) && near(d$share, c(1, 1, 1)))
check("in testa a ogni comunità le società con più legami", all(c("a1", "b1", "c1") %in% unlist(d$top)) && all(lengths(d$top) == 4L))

cat("NA 2: tutte le prove superate\n")
