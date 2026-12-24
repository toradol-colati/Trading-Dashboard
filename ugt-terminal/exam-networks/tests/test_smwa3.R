# Prova della rete dei gruppi di SMWA 3 su annunci scritti a mano, con i risultati calcolati a mano.
# Uso: Rscript tests/test_smwa3.R (dalla cartella del servizio).
#
#   Venti pump in venti giorni. A e B annunciano insieme i primi otto, B sempre due secondi dopo A.
#   C annuncia da solo i pump 9-14; D i pump 13-20 e, con A, il pump 1 (un secondo prima di A).
#   E annuncia solo il pump 20, con D, nello stesso secondo.

root <- normalizePath(".")
setwd(file.path(root, "r"))
source("lib.R")
source("smwa3_lib.R")
setwd(root)

check <- function(what, ok) { cat(if (isTRUE(ok)) "ok   " else "FAIL ", what, "\n", sep = ""); if (!isTRUE(ok)) quit(status = 1) }
near <- function(a, b) isTRUE(all.equal(unname(a), unname(b), tolerance = 1e-8))

day <- function(i) sprintf("2021-03-%02d", i)
M <- rbind(
  data.table(event = 1:8, group = "A", t = 1000 * (1:8)),
  data.table(event = 1:8, group = "B", t = 1000 * (1:8) + 2),
  data.table(event = 9:14, group = "C", t = 1000 * (9:14)),
  data.table(event = 13:20, group = "D", t = 1000 * (13:20)),
  data.table(event = 1L, group = "D", t = 999),
  data.table(event = 20L, group = "E", t = 20000)
)
M[, day := day(event)]
M <- rbind(M, M[1])                                   # una riga doppia non conta due volte

x <- smwa3_pairs(M)
P <- x$P
row <- function(g1, g2) P[a == g1 & b == g2]
check("gruppi: A 8, B 8, C 6, D 9, E 1", identical(x$G$pumps, c(8L, 8L, 6L, 9L, 1L)))
check("coppie con periodi sovrapposti: 5 (C non incontra A e B; E incontra solo D)", nrow(P) == 5L && identical(paste(P$a, P$b), c("A B", "A D", "B D", "C D", "D E")))
ab <- row("A", "B")
check("A-B: otto pump in comune sugli otto giorni in cui entrambi sono attivi", ab$shared == 8L && ab$N == 8L && ab$na == 8L && ab$nb == 8L)
check("A-B: attesi 8, quindi nessuna sorpresa (p = 1)", near(ab$expected, 8) && near(ab$p, 1))
check("A-B: A precede sempre, di due secondi", ab$a_first == 8L && ab$b_first == 0L && near(ab$lag, 2))
ad <- row("A", "D")
check("A-D: un pump in comune negli otto giorni comuni, in cui D ne ha uno solo", ad$shared == 1L && ad$N == 8L && ad$na == 8L && ad$nb == 1L)
check("A-D: D precede di un secondo", ad$a_first == 0L && ad$b_first == 1L && near(ad$lag, -1))
cd <- row("C", "D")
check("C-D: nei giorni 9-14 C annuncia tutti e sei i pump, D due: due in comune erano attesi", cd$shared == 2L && cd$N == 6L && cd$na == 6L && cd$nb == 2L && near(cd$expected, 2) && near(cd$p, 1))
de <- row("D", "E")
check("D-E: stesso secondo, nessuno precede", de$shared == 1L && de$a_first == 0L && de$b_first == 0L && near(de$lag, 0))

# una coppia che il caso non spiega: su 40 pump, F e G ne annunciano 6 ciascuno e sempre gli stessi
M2 <- rbind(data.table(event = 1:40, group = "H", t = 1:40), data.table(event = 1:6, group = "F", t = 1:6), data.table(event = 1:6, group = "G", t = 1:6 + 5),
            data.table(event = 35:40, group = "F", t = 35:40))
M2[, day := sprintf("2021-%02d-%02d", 1L + (event - 1L) %/% 28L, 1L + (event - 1L) %% 28L)]
x2 <- smwa3_pairs(M2)
fg <- x2$P[a == "F" & b == "G"]
check("F-G: 6 in comune su N = 6 giorni comuni non dice nulla", fg$N == 6L && near(fg$p, 1))
fh <- x2$P[a == "F" & b == "H"]
check("F-H: H annuncia tutto, quindi 12 in comune erano attesi", fh$shared == 12L && near(fh$expected, 12) && near(fh$p, 1))
# G attivo per tutto il periodo ma insieme a F solo nei primi sei: 6 in comune, attesi 12 * 7 / 40
M3 <- rbind(M2, data.table(event = 40L, group = "G", t = 45, day = M2[event == 40L, day][1]))
x3 <- smwa3_pairs(M3)
fg <- x3$P[a == "F" & b == "G"]
check("F-G: attesi 12 * 7 / 40 = 2,1", fg$shared == 7L && near(fg$expected, 12 * 7 / 40))
check("F-G: p dell'ipergeometrica calcolata a parte", near(fg$p, phyper(6, 12, 28, 7, lower.tail = FALSE)))
check("F-G: p = 1 / choose(40, 7) * choose(12, 7)", near(fg$p, choose(12, 7) / choose(40, 7)))
net <- smwa3_network(M3, alpha = 0.01)
check("tenuto solo F-G (soglia 0,01 / 3 coppie)", identical(net$P[keep == TRUE, paste(a, b)], "F G"))
check("comunità: F e G insieme, H senza legami nella 0", identical(net$G[order(group), community], c(1L, 1L, 0L)))
check("pump con più gruppi: H e F in 12, sempre primi a pari merito; G in 7, mai primo",
      identical(net$G[order(group), crowd], c(12L, 7L, 12L)) && identical(net$G[order(group), first], c(12L, 0L, 12L)))
sh <- smwa3_shuffled(M3, alpha = 0.01, runs = 5L)
check("con i gruppi scambiati a caso le prove girano e rendono un numero per prova", length(sh) == 5L && all(is.finite(sh)))

# disposizione con molti nodi senza legami: componenti affiancate in alto, nodi soli in fila in basso
g <- graph_from_data_frame(data.frame(a = c("A", "B", "C", "E"), b = c("B", "C", "A", "F"), lw = 1),
                           directed = FALSE, vertices = data.frame(name = c("A", "B", "C", "D", "E", "F", "G", "H")))
lay <- xn_layout_linked(g, size = c(1, 1, 1, 5, 1, 1, 9, 2), seed = 1L, wattr = "lw")
xy <- lay$xy
check("disposizione: coordinate finite in [0, 1]", all(is.finite(xy)) && all(xy >= 0 & xy <= 1))
check("disposizione: i nodi soli sono D, G, H, in fila dal più grande", identical(lay$lone, c(7L, 4L, 8L)) && all(diff(xy[lay$lone, 1]) > 0) && length(unique(xy[lay$lone, 2])) == 1L)
check("disposizione: i nodi soli stanno sotto tutti gli altri", max(xy[lay$lone, 2]) < min(xy[-lay$lone, 2]))
check("disposizione: la didascalia sta tra la fila e le componenti", lay$caption[2] > max(xy[lay$lone, 2]) && lay$caption[2] < min(xy[-lay$lone, 2]))
check("disposizione: la componente di tre nodi sta a sinistra di quella di due", max(xy[1:3, 1]) < min(xy[5:6, 1]))
check("disposizione: i due nodi di una coppia stanno uno sopra l'altro, vicini", near(xy[5, 1], xy[6, 1]) && abs(xy[5, 2] - xy[6, 2]) < 0.3)
check("disposizione: nessun nodo sopra un altro", nrow(unique(round(xy, 6))) == 8L)
none <- xn_layout_linked(make_empty_graph(3, directed = FALSE), size = c(1, 2, 3))
check("disposizione senza legami: tutti in fila, il più grande a sinistra", identical(none$lone, c(3L, 2L, 1L)) && all(diff(none$xy[none$lone, 1]) > 0))
full <- xn_layout_linked(make_ring(5))
check("disposizione senza nodi soli: nessuna fascia bassa e nessuna didascalia", length(full$lone) == 0L && is.na(full$caption[1]) && min(full$xy[, 2]) < 0.2)
cat("SMWA 3: tutte le prove superate\n")
