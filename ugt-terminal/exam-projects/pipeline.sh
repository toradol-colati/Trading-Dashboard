#!/bin/sh
# One daily run: new prices, daily series, then the models of each project.
set -eu
cd /app/data
python3 collect.py --root /data --pause 20
Rscript build_daily.R /data
cp assets.csv /data/assets.csv          # the R scripts read assets.csv next to daily/ (EXAM_DATA)
mkdir -p /data/bayesian/output /data/bayesian/figures
cd /app/bayesian/R
EXAM_DATA=/data Rscript daily.R "${EXAM_CORES:-2}"
