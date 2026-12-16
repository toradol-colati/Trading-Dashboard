# Results kept in the repository

`jpr_sim_table.csv` is the output of `R/3a_jpr_simulation.R` (sampling experiment of Jacquier,
Polson and Rossi, 1994: 9 cells, 200 samples each, fixed seeds). The experiment takes hours and
the daily service does not rerun it, so this copy is what the UGT page shows; `export_ugt.R`
prefers `output/jpr_sim_table.csv` when 3a has been run on the same machine.

`jpr_published.csv` holds the means over the samples of the posterior mean of delta published by
JPR (their Table 7), as reproduced in Sandmann and Koopman (1997), LSE Financial Markets Group
Discussion Paper 248, Table 2.
