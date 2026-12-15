# Daily returns and realized variances from the 5-minute bars saved by collect.py
# Run (from this folder): Rscript build_daily.R [root]     root defaults to this folder
# Input : <root>/raw/<ASSET>/<YYYY-MM>.csv.gz, columns time (bar opening time, Unix seconds UTC), close
# Output: <root>/daily/<ASSET>.csv, columns
#   date   trading day. Crypto: the UTC calendar day. Other assets: the day that ends at
#          17:00 New York time (the usual close of currencies, gold and index CFDs), so the
#          Sunday evening reopening belongs to Monday. New York time follows daylight saving.
#   close  last 5-minute close of the day
#   r      close-to-close log return in percent, 100 log(close_t / close_{t-1})
#   rv     realized variance in percent^2: sum of the squared 5-minute log returns of the day
#   nbars  number of 5-minute bars of the day
# The first 5-minute return of a day starts from the last close of the previous day, so it
# contains the overnight or weekend gap, and the 5-minute returns of a day add up exactly to r.
# A day with fewer than half the usual bars (holiday, early close, data gap) is merged into the
# next day: its returns are added to the next day's r and rv, which then cover both days.
# The manifest of collect.py gives the source of each UTC day; the 5-minute return between two
# bars from different sources (HistData and Dukascopy may quote different levels) is set to
# zero, so it enters neither r nor rv.
args <- commandArgs(trailingOnly=TRUE)
root <- if (length(args)) args[1] else '.'
assets <- read.csv('assets.csv')
dir.create(file.path(root, 'daily'), showWarnings=FALSE)
#######################################################################
for (i in seq_len(nrow(assets))) {
  a <- assets$asset[i]; w <- assets$week[i]
  files <- list.files(file.path(root, 'raw', a), pattern='\\.csv\\.gz$', full.names=TRUE)
  if (!length(files)) { cat(a, ': no data\n'); next }
  b <- do.call(rbind, lapply(files, read.csv))
  b <- b[order(b$time), ]; b <- b[!duplicated(b$time), ]
  tm <- as.POSIXct(b$time, origin='1970-01-01', tz='UTC')
  # trading day of each bar (bars are labelled by their opening time)
  day <- if (w == 7) as.Date(tm) else as.Date(format(tm + 7*3600, tz='America/New_York'))
  x <- c(NA, 100*diff(log(b$close)))              # 5-minute log returns in percent
  man <- file.path(root, 'raw', a, 'manifest.csv')
  M <- if (file.exists(man)) read.csv(man) else data.frame(date=character(0))
  if (is.null(M$src)) M$src <- rep(assets$source[i], nrow(M))
  src <- M$src[match(format(tm, '%Y-%m-%d'), M$date)]; src[is.na(src)] <- 'unknown'
  cut <- c(FALSE, src[-1] != src[-length(src)])  # return across a change of source
  x[cut] <- 0
  D <- data.frame(date  = as.Date(sort(unique(day))),
                  close = as.numeric(tapply(b$close, day, function(v) v[length(v)])),
                  r     = as.numeric(tapply(x, day, sum)),
                  rv    = as.numeric(tapply(x^2, day, sum)),
                  nbars = as.numeric(tapply(x, day, length)))
  # merge short days into the next one (the loop runs forward, so chains of short days add up)
  short <- D$nbars < 0.5*median(D$nbars)
  for (j in which(short)) if (j < nrow(D)) {
    D$r[j+1] <- D$r[j+1] + D$r[j]; D$rv[j+1] <- D$rv[j+1] + D$rv[j]; D$nbars[j+1] <- D$nbars[j+1] + D$nbars[j]
  }
  D <- D[!short & !is.na(D$r), ]                  # the first day has no previous close
  write.csv(D, file.path(root, 'daily', paste0(a, '.csv')), row.names=FALSE)
  cat(sprintf('%-6s %5d days %s to %s | short days merged %3d | source changes %d | sd(r) %.3f | mean(r^2)/mean(rv) %.3f | max 5-min |return| %.2f%%\n',
              a, nrow(D), D$date[1], D$date[nrow(D)], sum(short), sum(cut), sd(D$r), mean(D$r^2)/mean(D$rv),
              max(abs(x), na.rm=TRUE)))
}
