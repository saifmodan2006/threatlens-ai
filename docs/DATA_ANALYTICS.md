# Data analytics

Event and traffic counts use UTC source-event time. Flagged events triggered a rule or indicator. The prior period has equivalent duration. Events per second divides the count by the window length. Alert severity and incident counts use links to events in scope. Latency is receipt-to-processing time. Acknowledgment and resolution means use records with corresponding workflow timestamps. Those latency calculations cap at 10,000 rows.

Validity is (accepted + duplicates) divided by (accepted + duplicates + rejected + failed). Pending rows are excluded. Completeness measures populated values across five optional fields in accepted records.

Descriptive analysis uses up to 50,000 recent events. The UI shows Tukey IQR fences, standardized outliers, population variance and pairwise Pearson coefficients. The latter are undefined for constant features. Tail probabilities cannot be inferred from standardized distances in highly skewed flow data.

## Research sources

- CIC-IDS2017 requests citation of Sharafaldin, Lashkari and Ghorbani (2018). Its download form returned a server error during verification. [Publisher](https://www.unb.ca/cic/datasets/ids-2017.html)
- UNSW-NB15 grants academic research use with citations. Commercial use requires agreement with the authors. The publisher's file link redirected to Microsoft sign-in during verification. [Publisher](https://research.unsw.edu.au/projects/unsw-nb15-dataset)
- CIC-UNSW-NB15 is a relabeled augmentation with separate citation and provenance guidance. Its official download form also returned a server error. [Publisher](https://www.unb.ca/cic/datasets/cic-unsw-nb15.html)

Public research corpora were not imported. Keep authorized flow CSVs under ignored `data/raw`. The Polars converter maps documented aggregate features and labels. Headerless files need the publisher's feature headers first. Supply the genuine capture format and timezone where available. Untimestamped rows are suitable for capture-group research rather than dashboard upload. Keep the published training and test partitions separate. The default measured results use the reproducible synthetic generator.

```sh
python scripts/prepare_flows.py unsw data/raw/UNSW_NB15_training-set.csv data/processed/unsw-train.csv
```
