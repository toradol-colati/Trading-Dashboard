#!/usr/bin/env Rscript
# NA 2 - La rete dei legami dichiarati nei bilanci: chi è nominato da più società, se la concorrenza è ricambiata,
# se due bilanci si confermano a vicenda, se i gruppi che la rete forma da sola sono i settori.
#
# Nodi      le società con almeno un legame, come le scrive il passo na2_links (chi deposita un bilancio e chi è
#           soltanto nominato).
# Legami    un arco da chi scrive a chi è nominato, per tipo; per il disegno e per i gruppi, la rete dei contatti senza
#           verso.
# Ingresso  <lavoro>/links.csv   source, target, kind
#           <lavoro>/nodes.csv   id, name, sector (vuoto se non si conosce), filer (1 se si è letto il suo bilancio)
#           <lavoro>/spec.json   runs (reti casuali per ogni confronto), seed
# Uscita    <lavoro>/net_r.json
#
# Uso: Rscript na2_links.R <cartella di lavoro>

source("lib.R")
source("na2_lib.R")

args <- commandArgs(trailingOnly = TRUE)
if (length(args) < 1L) stop("uso: Rscript na2_links.R <cartella di lavoro>")
work <- args[1]
spec <- fromJSON(file.path(work, "spec.json"))
RUNS <- as.integer(spec$runs)
SEED <- as.integer(spec$seed)

L <- na2_links(fread(file.path(work, "links.csv"), encoding = "UTF-8", colClasses = "character", na.strings = NULL))
N <- fread(file.path(work, "nodes.csv"), encoding = "UTF-8", colClasses = list(character = c("id", "name", "sector"), integer = "filer"), na.strings = NULL)
if (!nrow(L)) stop("nessun legame da mettere in rete")
ids <- sort(unique(c(L$source, L$target)))
N <- N[id %in% ids]
missing <- setdiff(ids, N$id)
if (length(missing)) N <- rbind(N, data.table(id = missing, name = missing, sector = "", filer = 0L))
N <- N[match(ids, id)]
filers <- N[filer == 1L, id]
sector <- setNames(N$sector, N$id)
xn_log("legami ", nrow(L), ", società ", length(ids), ", di cui con un bilancio letto ", length(filers))

tg <- na2_ties(L, ids)
cp <- components(tg)
member <- na2_communities(tg, SEED)
match_s <- na2_sector_match(tg, member, sector, RUNS, SEED)
xn_log("gruppi ", length(unique(member)), ", accordo con i settori ", format(match_s$nmi, digits = 3), " (reti casuali ", format(match_s$null_mean, digits = 3), ")")
rec <- lapply(NA2_KINDS, function(k) na2_reciprocity(L, filers, k, RUNS, SEED))
conf <- na2_confirmed(L, filers)
named <- na2_named(L, 10L)
groups <- na2_describe(tg, member, sector)

lay <- xn_layout_linked(tg, size = degree(tg), seed = SEED, wattr = "weight")
deg <- degree(tg)
out_deg <- L[, .(n = uniqueN(target)), by = .(id = source)]
in_deg <- L[, .(n = uniqueN(source)), by = .(id = target)]
nodes <- data.table(id = ids, x = round(lay$xy[, 1], 4), y = round(lay$xy[, 2], 4), degree = as.integer(deg),
                    names = out_deg$n[match(ids, out_deg$id)], named = in_deg$n[match(ids, in_deg$id)],
                    group = as.integer(member[ids]), filer = N$filer)
nodes[is.na(names), names := 0L]
nodes[is.na(named), named := 0L]
el <- as_data_frame(tg, what = "edges")
edges <- data.table(s = el$from, t = el$to, w = as.integer(el$weight))

xn_write_json(list(
  facts = list(nodes = length(ids), filers = length(filers), links = nrow(L), ties = ecount(tg),
               by_kind = as.list(setNames(vapply(NA2_KINDS, function(k) sum(L$kind == k), integer(1)), NA2_KINDS)),
               components = cp$no, largest = max(cp$csize), groups = length(unique(member))),
  named = named, reciprocity = rec, confirmed = conf, sectors = match_s, groups = groups, nodes = nodes, edges = edges
), file.path(work, "net_r.json"))
xn_log("scritto net_r.json")
