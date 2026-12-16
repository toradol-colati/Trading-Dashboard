# Exam projects (Bayesian Econometrics, PBF): daily collector (Python standard library) and
# models (base R). Writes only to the volume mounted at /data.
FROM r-base:4.5.1
RUN apt-get update && apt-get install -y --no-install-recommends python3 ca-certificates tzdata \
    && rm -rf /var/lib/apt/lists/*
RUN useradd -m -u 1001 exam && mkdir -p /data && chown exam /data
WORKDIR /app
COPY data/collect.py data/build_daily.R data/assets.csv data/
COPY common/ common/
COPY bayesian/R/ bayesian/R/
COPY bayesian/results/ bayesian/results/
COPY run_daily.sh pipeline.sh ./
# outputs and figures of the scripts live on the volume
RUN ln -s /data/bayesian/output bayesian/output && ln -s /data/bayesian/figures bayesian/figures
USER exam
CMD ["sh", "/app/run_daily.sh"]
