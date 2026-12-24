# Prova della propagazione di NA 3 su una rete scritta a mano, con i risultati calcolati a mano (docs/na3.md,
# "Esempio svolto"). Uso: Rscript tests/test_na3.R (dalla cartella del servizio).
#
#   MAKER tiene 60 di USDC e 90 di ETH; emette DAI (debito 100), che si crea alla pari da USDC
#   POOL  tiene 50 di DAI e 50 di USDC; emette LP (quota)
#   VAULT tiene 40 di LP e 10 di ETH; emette VLT (quota)
#   LEND  tiene 80 di ETH e 20 di DAI

root <- normalizePath(".")
setwd(file.path(root, "r"))
source("lib.R")
source("na3_lib.R")
setwd(root)

check <- function(what, ok) { cat(if (isTRUE(ok)) "ok   " else "FAIL ", what, "\n", sep = ""); if (!isTRUE(ok)) quit(status = 1) }
near <- function(a, b) isTRUE(all.equal(unname(a), unname(b), tolerance = 1e-8))

P <- data.table(protocol = c("MAKER", "POOL", "VAULT", "LEND"), name = c("Maker", "Pool", "Vault", "Lend"), category = c("CDP", "Dexs", "Yield", "Lending"))
holdings <- data.table(protocol = c("MAKER", "MAKER", "POOL", "POOL", "VAULT", "VAULT", "LEND", "LEND"),
                       token = c("USDC", "ETH", "DAI", "USDC", "LP", "ETH", "ETH", "DAI"),
                       usd = c(60, 90, 50, 50, 40, 10, 80, 20))
claims <- data.table(token = c("DAI", "LP", "VLT"), issuer = c("MAKER", "POOL", "VAULT"), type = c("debt", "share", "share"), debt = c(100, NA, NA))
par <- data.table(token = "DAI", source = "USDC")
net <- na3_net(P, holdings, claims, par)
check("valori dei protocolli: 150, 100, 50, 100", near(net$P$tvl, c(150, 100, 50, 100)))

# USDC perde il 20%, regola dei conti (Eisenberg-Noe) con la creazione alla pari
r <- na3_clear(net, c(USDC = 0.2), "clearing", TRUE)
check("con la creazione alla pari DAI scende quanto USDC", near(r$x[c("USDC", "DAI", "LP", "VLT", "ETH")], c(0.8, 0.8, 0.8, 0.84, 1)))
check("perdite dei protocolli: 8%, 20%, 16%, 4%", near(r$protocols$share, c(0.08, 0.20, 0.16, 0.04)))
check("perdita diretta: 12, 10, 0, 0", near(r$protocols$direct, c(12, 10, 0, 0)))
check("perdita indiretta: 0, 10, 8, 4", near(r$protocols$indirect, c(0, 10, 8, 4)))
check("giri dei token: USDC 0, DAI e LP 2, VLT 3, ETH mai", identical(unname(r$round[c("USDC", "DAI", "LP", "VLT", "ETH")]), c(0L, 2L, 2L, 3L, NA)))
check("giri dei protocolli: 1, 1, 2, 2", identical(as.integer(r$protocols$round), c(1L, 1L, 2L, 2L)))
check("nessun debito scoperto: le garanzie (138) coprono ancora il debito (100)", near(r$unpaid, 0))

# senza la creazione alla pari le garanzie (138) coprono il debito (100): DAI non perde nulla
r <- na3_clear(net, c(USDC = 0.2), "clearing", FALSE)
check("Eisenberg-Noe senza creazione alla pari: DAI intatto", near(r$x[c("DAI", "LP", "VLT")], c(1, 0.9, 0.92)))
check("perdite: 8%, 10%, 8%, 0%", near(r$protocols$share, c(0.08, 0.10, 0.08, 0)))
check("LEND non è toccato", is.na(r$protocols$round[4]) && r$protocols$loss[4] == 0)
check("debito scoperto nullo", near(r$unpaid, 0))

# DebtRank: il cuscinetto passa da 50 a 38, DAI perde il 24%
r <- na3_clear(net, c(USDC = 0.2), "debtrank", FALSE)
check("DebtRank: DAI 0,76, LP 0,78, VLT 0,824", near(r$x[c("DAI", "LP", "VLT")], c(0.76, 0.78, 0.824)))
check("LEND perde 4,8", near(r$protocols$loss[4], 4.8))

# in proporzione alle garanzie: 138 / 150
r <- na3_clear(net, c(USDC = 0.2), "prorata", FALSE)
check("in proporzione: DAI 0,92, LP 0,86, VLT 0,888", near(r$x[c("DAI", "LP", "VLT")], c(0.92, 0.86, 0.888)))

# USDC a zero: le garanzie (90) non coprono più il debito (100)
r <- na3_clear(net, c(USDC = 1), "clearing", FALSE)
check("Eisenberg-Noe con insolvenza: DAI vale 0,9", near(r$x["DAI"], 0.9))
check("debito scoperto: 10", near(r$unpaid, 10))
check("POOL: 50 x 0,9 + 0 = 45", near(r$protocols$after[2], 45))
s <- na3_summary(net, r)
check("riassunto: diretta 110, totale 60 + 55 + 22 + 2", near(c(s$direct, s$total), c(110, 60 + 55 + 22 + 2)))

# garanzie che la fonte non vede: debito 200 su 150 visti, 50 si assumono intatti
claims2 <- copy(claims)[token == "DAI", debt := 200]
r <- na3_clear(na3_net(P, holdings, claims2, NULL), c(USDC = 0.2), "clearing", FALSE)
check("senza cuscinetto visibile la perdita passa tutta: (138 + 50) / 200", near(r$x["DAI"], 0.94))

# un token colpito resta al valore dato anche se un legame lo tirerebbe più giù
r <- na3_clear(net, c(USDC = 0.5, DAI = 0.1), "clearing", TRUE)
check("il valore di un token colpito è quello dato", near(r$x[c("USDC", "DAI")], c(0.5, 0.9)))

# catena di creazione alla pari e ciclo di quote
P3 <- data.table(protocol = c("A", "B"), name = c("A", "B"), category = "x")
h3 <- data.table(protocol = c("A", "A", "B", "B"), token = c("TB", "USDC", "TA", "ETH"), usd = c(50, 50, 50, 50))
c3 <- data.table(token = c("TA", "TB"), issuer = c("A", "B"), type = "share", debt = NA_real_)
p3 <- data.table(token = c("W1", "W2"), source = c("USDC", "W1"))
n3 <- na3_net(P3, h3, c3, p3)
r <- na3_clear(n3, c(USDC = 0.3), "clearing", TRUE)
# TA = (50 TB + 35) / 100, TB = (50 TA + 50) / 100: TA = 0,8, TB = 0,9
check("ciclo di quote: TA 0,8 e TB 0,9", near(r$x[c("TA", "TB")], c(0.8, 0.9)) && r$converged)
check("catena alla pari: W1 e W2 seguono USDC nello stesso giro", near(r$x[c("W1", "W2")], c(0.7, 0.7)) && identical(unname(r$round[c("W1", "W2")]), c(2L, 2L)))

# nessuna perdita senza scenario; grafo delle dipendenze
r <- na3_clear(net, c(USDC = 0), "clearing", TRUE)
check("scenario nullo: nessuna perdita", all(r$x == 1) && sum(r$protocols$loss) == 0)
g <- na3_graph(net)
check("grafo: 4 protocolli, 5 token, 8 + 3 + 1 archi", vcount(g) == 9 && ecount(g) == 12)
check("da USDC si raggiungono tutti tranne ETH", {
  reach <- names(subcomponent(g, "t:USDC", mode = "out"))
  setequal(reach, c("t:USDC", "p:MAKER", "p:POOL", "t:DAI", "t:LP", "p:VAULT", "t:VLT", "p:LEND"))
})
# rimescolamento: stessi gradi dai due lati, stessi importi per protocollo, nessuna coppia ripetuta
hs <- na3_shuffle(holdings, swaps = 20L, seed = 7L)
check("il rimescolamento conserva i gradi e gli importi", identical(sort(table(hs$protocol)), sort(table(holdings$protocol))) &&
        identical(sort(table(hs$token)), sort(table(holdings$token))) && identical(hs$usd, holdings$usd) && !anyDuplicated(hs[, .(protocol, token)]))
st <- na3_stress(net, c("USDC", "ETH"), 0.2, "clearing", TRUE)
check("tabella del danno: USDC 22 diretti e 22 indiretti, ETH 36 diretti", near(st$direct, c(22, 36)) && near(st$indirect[1], 22))
cat("NA 3: tutte le prove superate\n")
