# Prova della rete dei fondi di NA 1 su portafogli scritti a mano, con i risultati calcolati a mano.
# Uso: Rscript tests/test_na1.R (dalla cartella del servizio).

root <- normalizePath(".")
setwd(file.path(root, "r"))
source("lib.R")
source("na1_lib.R")
setwd(root)

check <- function(what, ok) { cat(if (isTRUE(ok)) "ok   " else "FAIL ", what, "\n", sep = ""); if (!isTRUE(ok)) quit(status = 1) }
near <- function(a, b, tol = 1e-8) isTRUE(all.equal(unname(a), unname(b), tolerance = tol))

# ----------------------------------------------------------------------------------------------------------------------
# sovrapposizione
# ----------------------------------------------------------------------------------------------------------------------
H <- data.table(fund = c("A", "A", "A", "B", "B", "B", "C", "A"), issuer = c("1", "2", "3", "1", "3", "4", "4", "3"),
                w = c(0.5, 0.3, 0.1, 0.4, 0.3, 0.3, 1.0, 0.1))            # due righe di A sulla società 3: si sommano
W <- na1_matrix(H)
check("matrice: tre fondi, quattro società, le due righe della stessa società sommate", identical(dim(W), c(3L, 4L)) && near(W["A", "3"], 0.2))
O <- na1_overlap(W)
check("A e B hanno in comune 0,4 della società 1 e 0,2 della 3", near(O["A", "B"], 0.6) && near(O["B", "A"], 0.6))
check("A e C niente, B e C lo 0,3 della società 4", near(O["A", "C"], 0) && near(O["B", "C"], 0.3))
check("sulla diagonale la quota investita in società", near(diag(O), c(1, 1, 1)))

# ----------------------------------------------------------------------------------------------------------------------
# modello casuale
# ----------------------------------------------------------------------------------------------------------------------
B <- rbind(f1 = c(1, 1, 1, 0, 0, 0), f2 = c(0, 0, 0, 1, 1, 1), f3 = c(1, 1, 0, 1, 0, 0), f4 = c(0, 0, 1, 0, 1, 1))
fit <- na1_bicm(B)
check("tre società per fondo e due fondi per società: ogni legame ha probabilità un mezzo", near(fit$P, matrix(0.5, 4, 1)) && identical(fit$count, 6))
B2 <- rbind(cbind(B, 1), f5 = 0)                                         # una società di tutti, un fondo vuoto
fit2 <- na1_bicm(B2)
full <- fit2$group[7]
check("la società posseduta da tutti i fondi non vuoti ha probabilità 1, il fondo vuoto 0",
      near(fit2$P[1:4, full], rep(1, 4)) && near(fit2$P["f5", ], rep(0, ncol(fit2$P))) && near(fit2$P[1:4, -full], rep(0.5, 4)))
set.seed(3)
B3 <- matrix(as.numeric(runif(12 * 200) < rep(seq(0.02, 0.6, length.out = 12), 200) * rep(runif(200)^2, each = 12) * 2), nrow = 12)
B3 <- B3[, colSums(B3) > 0]
rownames(B3) <- paste0("f", 1:12)
fit3 <- na1_bicm(B3)
P3 <- fit3$P[, fit3$group]
check("rete qualunque: i gradi attesi sono quelli veri, per i fondi e per le società",
      near(rowSums(P3), rowSums(B3), 1e-7) && near(colSums(P3), colSums(B3), 1e-7) && all(P3 >= 0 & P3 <= 1))

# ----------------------------------------------------------------------------------------------------------------------
# somma di binomiali
# ----------------------------------------------------------------------------------------------------------------------
check("una binomiale: come pbinom", near(na1_tail(10, 0.3, 4), pbinom(3, 10, 0.3, lower.tail = FALSE), 1e-10))
d <- outer(dbinom(0:2, 2, 0.3), dbinom(0:3, 3, 0.6))
by_hand <- sum(d[outer(0:2, 0:3, "+") >= 3])
check("due binomiali: come l'elenco di tutti i casi", near(na1_tail(c(2, 3), c(0.3, 0.6), 3), by_hand, 1e-10))
check("un gruppo certo sposta la soglia", near(na1_tail(c(3, 5), c(1, 0.2), 4), 1 - 0.8^5, 1e-10))
check("soglia a zero: certo; oltre il massimo: impossibile", na1_tail(c(2, 3), c(0.3, 0.6), 0) == 1 && na1_tail(c(2, 3), c(0.3, 0.6), 6) == 0)
check("coda lontanissima: zero senza calcolo", na1_tail(1000, 0.01, 200) == 0)
check("molte società: come pbinom", near(na1_tail(5000, 0.4, 2100), pbinom(2099, 5000, 0.4, lower.tail = FALSE), 1e-6))
check("calcolo fermato prima del massimo: come pbinom", near(na1_tail(12000, 0.001, 25), pbinom(24, 12000, 0.001, lower.tail = FALSE), 1e-6))
check("probabilità piccola: giusta entro l'uno per cento", near(na1_tail(12000, 0.001, 40), pbinom(39, 12000, 0.001, lower.tail = FALSE), 1e-2))

# ----------------------------------------------------------------------------------------------------------------------
# legami confermati, famiglie
# ----------------------------------------------------------------------------------------------------------------------
# Otto fondi su trecento società. I fondi 1-3 possiedono le stesse trenta società (1-30) più dieci a caso; i fondi
# 4-6 le società 31-60 più dieci a caso; i fondi 7 e 8 quaranta società a caso tra le altre.
set.seed(11)
Bv <- matrix(0, 8, 300, dimnames = list(paste0("f", 1:8), as.character(1:300)))
for (a in 1:3) { Bv[a, 1:30] <- 1; Bv[a, sample(61:300, 10)] <- 1 }
for (a in 4:6) { Bv[a, 31:60] <- 1; Bv[a, sample(61:300, 10)] <- 1 }
for (a in 7:8) Bv[a, sample(61:300, 40)] <- 1
Bv <- Bv[, colSums(Bv) > 0]
pairs <- na1_validate(Bv, alpha = 0.01)
kept <- pairs[keep == TRUE, paste(a, b)]
check("28 coppie provate", nrow(pairs) == 28L)
check("confermati tutti e soli i legami dentro i due gruppi", setequal(kept, c("f1 f2", "f1 f3", "f2 f3", "f4 f5", "f4 f6", "f5 f6")))
r12 <- pairs[a == "f1" & b == "f2"]
# tutti i fondi possiedono quaranta società: nel modello casuale ognuno ha una società posseduta da u fondi con
# probabilità u/8, e due fondi ne hanno in comune, in media, la somma di (u/8)^2
check("f1-f2: almeno trenta società in comune contro le circa dodici attese", r12$shared >= 30L && near(r12$expected, sum((colSums(Bv) / 8)^2)) &&
        r12$expected < 13 && r12$p < 1e-5)
r78 <- pairs[a == "f7" & b == "f8"]
check("f7-f8: le società in comune sono quelle che dà il caso", !r78$keep && r78$p > 0.01)
check("società in comune contate bene", r78$shared == sum(Bv["f7", ] * Bv["f8", ]))
plc <- na1_placebo(na1_bicm(Bv), rownames(Bv), alpha = 0.01, runs = 10L)
check("reti estratte dal modello casuale: nessun legame confermato, o quasi", length(plc) == 10L && mean(plc) <= 0.2)

Wv <- Bv / rowSums(Bv)
Ov <- na1_overlap(Wv)
fam <- na1_families(pairs, Ov, rownames(Bv))
check("due famiglie di tre fondi, numerate dalla prima in ordine di nome; f7 e f8 senza famiglia",
      identical(unname(fam$family), c(1L, 1L, 1L, 2L, 2L, 2L, 0L, 0L)))
check("grado e forza: f1 ha due legami confermati, pesati con la sovrapposizione",
      fam$degree[["f1"]] == 2L && near(fam$strength[["f1"]], Ov["f1", "f2"] + Ov["f1", "f3"]) && fam$degree[["f7"]] == 0L)
check("modularità positiva", fam$modularity > 0.3)

# ----------------------------------------------------------------------------------------------------------------------
# affollamento, grandezze, vendite forzate
# ----------------------------------------------------------------------------------------------------------------------
Wc <- rbind(a = c(0.5, 0.5, 0), b = c(0.2, 0, 0.8))
colnames(Wc) <- c("1", "2", "3")
cr <- na1_crowding(Wc, c(100, 300))
check("dollari posseduti: 110, 50, 240; quote 27,5%, 12,5%, 60%; fondi 2, 1, 1",
      near(cr$held, c(110, 50, 240)) && near(cr$share, c(0.275, 0.125, 0.6)) && identical(cr$funds, c(2L, 1L, 1L)))

wb <- (40:1) / sum(40:1)                                                 # il fondo di tutto il mercato: 40 società
Ws <- matrix(0, 3, 42, dimnames = list(c("VT", "VTI", "ALTRO"), as.character(1:42)))
Ws["VT", 1:40] <- wb * 0.98                                              # investito al 98%
Ws["VTI", 1:30] <- wb[1:30]; Ws["VTI", 41] <- 0.001                      # i primi trenta, più una società che VT non ha
Ws["VTI", ] <- Ws["VTI", ] / sum(Ws["VTI", ])
Ws["ALTRO", 42] <- 1
sz <- na1_sizes(Ws, c("VTI", "VXUS", "VT"), "VT")
k <- 1 / (sum(wb[1:30]) + 0.001)
check("scala del fondo parziale: il rapporto tra i suoi pesi e quelli del fondo di tutto il mercato", near(sz$scale[["VTI"]], k) && sz$scale[["VT"]] == 1)
check("società di entrambi: la stessa grandezza dai due fondi", near(sz$size[1:40], wb))
check("società del solo fondo parziale: riportata all'unità; società di nessuno: senza grandezza",
      near(sz$size[["41"]], 0.001 * k / k) && is.na(sz$size[["42"]]) && sz$from[["41"]] == "VTI" && sz$from[["35"]] == "VT")
check("senza il fondo di misura il calcolo si ferma", inherits(try(na1_sizes(Ws[-1, ], "VTI", "VT"), silent = TRUE), "try-error"))

Wp <- rbind(a = c(0.6, 0.4), b = c(1.0, 0))
colnames(Wp) <- c("1", "2")
pr <- na1_pressure(Wp, c(100, 200), c(0.5, 0.25))
check("perdite incrociate: 136, 240, 120, 400", near(as.vector(pr$R), c(136, 120, 240, 400)))
check("peso sugli altri 120 e 240; esposizione agli altri 240 e 120; proprie vendite 136 e 400",
      near(pr$system, c(120, 240)) && near(pr$exposed, c(240, 120)) && near(pr$own, c(136, 400)))
Hd <- as.vector(crossprod(Wp, c(100, 200)))
check("perdita del dollaro medio se vendono tutti: 472, cioè somma di (dollari posseduti)^2 / grandezza, diviso il patrimonio",
      near(pr$all, 472) && near(pr$all, sum(Hd^2 / c(0.5, 0.25)) / 300))
pr2 <- na1_pressure(Wp, c(100, 200), c(0.5, NA))
check("società senza grandezza: fuori dal calcolo, e la quota coperta lo dice", near(pr2$covered, c(0.6, 1)) && near(pr2$R[1, 1], 100 * 0.36 / 0.5))
check("un portafoglio metà e metà: 140 se vende a, 200 se vende b", near(na1_pressure_on(c(0.5, 0.5), Wp, c(100, 200), c(0.5, 0.25)), c(140, 200)))

# ----------------------------------------------------------------------------------------------------------------------
# lo script intero su tre date
# ----------------------------------------------------------------------------------------------------------------------
work <- file.path(tempdir(), "na1")
dir.create(work, showWarnings = FALSE)
set.seed(5)
cap <- sort(rexp(400), decreasing = TRUE); cap <- cap / sum(cap)         # 400 società: 1-250 "Stati Uniti", 251-400 "resto"
mk <- function(idx, tilt = 1) { w <- cap[idx]^tilt; data.table(issuer = idx, w = 0.99 * w / sum(w)) }
plan <- list(VT = mk(1:400), VTI = mk(1:250), SP1 = mk(1:60), SP2 = mk(1:60, 1.02), SP3 = mk(1:62), GRW = mk(seq(1, 60, 2)),
             VAL = mk(seq(2, 60, 2)), SML1 = mk(120:250), SML2 = mk(125:250), INT1 = mk(251:400), INT2 = mk(251:380), INT3 = mk(260:400))
assets <- c(VT = 50, VTI = 400, SP1 = 600, SP2 = 500, SP3 = 300, GRW = 150, VAL = 120, SML1 = 80, SML2 = 60, INT1 = 200, INT2 = 150, INT3 = 90) * 1e9
dates <- c("2026-03-31", "2026-06-30", "2026-09-30")
HH <- rbindlist(lapply(dates, function(d) rbindlist(lapply(names(plan), function(f) {
  if (d == dates[1] && f == "INT3") return(NULL)                         # un fondo senza rendiconto alla prima data
  cbind(date = d, fund = f, plan[[f]])
}))))
FF <- unique(HH[, .(date, fund)])[, assets := assets[fund]]
gz <- gzfile(file.path(work, "holdings.csv.gz"), "w"); write.csv(HH, gz, row.names = FALSE); close(gz)
fwrite(FF, file.path(work, "funds.csv"))
fwrite(data.table(issuer = c(1, 2, 300, 999), x = c(0.5, 0.2, 0.2, 0.1)), file.path(work, "portfolio.csv"))
writeLines(toJSON(list(alpha = 0.01, runs = 5L, sticks = c("VTI", "VXUS", "VT"), base = "VT"), auto_unbox = TRUE), file.path(work, "spec.json"))
old <- setwd(file.path(root, "r")); out <- system2(file.path(R.home("bin"), "Rscript"), c("na1_funds.R", shQuote(work)), stdout = TRUE, stderr = TRUE); setwd(old)
check(paste("lo script termina:", paste(tail(out, 2), collapse = " | ")), is.null(attr(out, "status")))
res <- fromJSON(file.path(work, "study_r.json"), simplifyVector = TRUE)
check("tre date, l'ultima mostrata; dodici fondi, 400 società", res$facts$dates == 3L && res$facts$latest == "2026-09-30" && res$facts$funds == 12L && res$facts$issuers == 400L)
check("alla prima data un fondo in meno", identical(res$dates$funds, c(11L, 12L, 12L)))
check("66 coppie; le reti casuali non confermano legami", res$facts$pairs == 66L && res$facts$placebo_runs == 5L && res$facts$placebo_mean <= 0.4)
fm <- setNames(res$funds$family, res$funds$fund)
check("i fondi dello stesso mercato stanno nella stessa famiglia", fm[["SP1"]] == fm[["SP2"]] && fm[["SP1"]] == fm[["SP3"]] && fm[["INT1"]] == fm[["INT2"]] &&
        fm[["INT1"]] == fm[["INT3"]] && fm[["SML1"]] == fm[["SML2"]] && fm[["SP1"]] != fm[["INT1"]])
pp <- as.data.table(res$pairs)
check("i due fondi quasi uguali si sovrappongono per oltre il 95%, e il legame è confermato",
      pp[(a == "SP1" & b == "SP2")]$overlap > 0.95 && pp[(a == "SP1" & b == "SP2")]$keep)
check("un fondo del resto del mondo e uno degli Stati Uniti: nessuna società in comune, nessun legame",
      pp[(a == "INT1" & b == "SP1")]$shared == 0L && !pp[(a == "INT1" & b == "SP1")]$keep)
check("famiglie stabili tra le date", all(res$dates$nmi_prev[2:3] > 0.99) && is.na(res$dates$nmi_prev[1]))
check("vendite forzate calcolate, con tutto il patrimonio coperto", isTRUE(res$facts$has_pressure) && all(res$dates$covered > 0.999) && all(res$funds$covered > 0.999))
check("il fondo parziale è riportato all'unità del fondo di tutto il mercato", near(res$facts$sticks$VTI, 1 / sum(cap[1:250]), 1e-6))
fu <- as.data.table(res$funds)
check("il fondo più grande pesa sugli altri più del più piccolo dello stesso mercato", fu[fund == "SP1"]$system > fu[fund == "SP3"]$system)
check("portafoglio: il 90% sta su società della rete; somiglia a SP1 più che a INT1",
      near(res$facts$portfolio_matched, 0.9) && fu[fund == "SP1"]$overlap_me > fu[fund == "INT1"]$overlap_me)
cw <- as.data.table(res$crowd)
check("affollamento: la società 1 è la più posseduta, e la quota del portafoglio è riportata", cw$issuer[1] == "1" && near(cw[issuer == "1"]$mine, 0.5) && near(cw[issuer == "300"]$mine, 0.2))
check("ogni famiglia ha il suo riquadro", nrow(res$cells) == length(unique(res$funds$family)) && all(is.finite(res$funds$x)) && all(res$funds$x >= 0 & res$funds$x <= 1))
check("senza il valore del mercato nessuna società esce dal conto", length(res$facts$dropped) == 0L && all(res$dates$dropped == 0L) && all(is.na(res$dates$cap)))

# Con il valore del mercato: una società di cui i fondi avrebbero più di tutte le azioni esce dal conto delle vendite.
# Dollari posseduti dai fondi diviso la grandezza (qui la grandezza di ogni società è la sua quota del mercato):
held <- rep(0, 400)
for (f in names(plan)) held[plan[[f]]$issuer] <- held[plan[[f]]$issuer] + assets[[f]] * plan[[f]]$w
ratio <- held / cap
# le società con gli stessi fondi hanno lo stesso rapporto: il mercato è scelto così piccolo che il gruppo con il
# rapporto più alto risulta posseduto per più del tutto, e solo quello
steps <- sort(unique(signif(ratio, 6)), decreasing = TRUE)
C <- (steps[1] + steps[2]) / 2
out_of <- as.character(which(ratio > C))
writeLines(toJSON(list(alpha = 0.01, runs = 0L, sticks = c("VTI", "VXUS", "VT"), base = "VT", caps = list(`2026-09-30` = C)), auto_unbox = TRUE, digits = NA),
           file.path(work, "spec.json"))
old <- setwd(file.path(root, "r")); out <- system2(file.path(R.home("bin"), "Rscript"), c("na1_funds.R", shQuote(work)), stdout = TRUE, stderr = TRUE); setwd(old)
check(paste("lo script termina anche con il valore del mercato:", paste(tail(out, 1), collapse = " | ")), is.null(attr(out, "status")))
res2 <- fromJSON(file.path(work, "study_r.json"), simplifyVector = TRUE)
check("le società con una grandezza incoerente sono quelle attese, solo alla data che ha il valore del mercato",
      length(out_of) > 0L && length(out_of) < 400L && setequal(unlist(res2$facts$dropped), out_of) &&
        identical(res2$dates$dropped, c(0L, 0L, length(out_of))) && near(res2$dates$cap[3], C, 1e-7) && all(is.na(res2$dates$cap[1:2])))
check("le società escluse non hanno più una grandezza e la quota coperta scende", all(is.na(as.data.table(res2$crowd)[issuer %in% out_of]$size)) &&
        res2$dates$covered[3] < res$dates$covered[3] && res2$dates$all[3] < res$dates$all[3])
check("senza reti casuali chieste, nessuna prova sulle reti casuali", res2$facts$placebo_runs == 0L)
cat("tutte le prove superate\n")
