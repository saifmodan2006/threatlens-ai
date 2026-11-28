# Data analytics

Event and traffic counts use UTC source-event time. Flagged events triggered a rule or indicator. The prior period has equivalent duration. Events per second divides the count by the window length. Alert severity and incident counts use links to events in scope. Latency is receipt-to-processing time. Acknowledgment and resolution means use records with corresponding workflow timestamps. Those latency calculations cap at 10,000 rows.

Validity is (accepted + duplicates) divided by (accepted + duplicates + rejected + failed). Pending rows are excluded. Completeness is the percentage populated across source IP, destination IP, bytes, packets and duration in currently retained events. The denominator is five times the retained row count. Completed job totals remain historical after retention. A missing denominator produces a null result.

Descriptive analysis uses up to 50,000 recent events. The UI shows Tukey IQR fences, standardized outliers, population variance and pairwise Pearson coefficients. The latter are undefined for constant features. Tail probabilities cannot be inferred from standardized distances in highly skewed flow data.

## Research sources

- CIC-IDS2017 requests citation of Sharafaldin, Lashkari and Ghorbani (2018). Its download form returned a server error during verification. [Publisher](https://www.unb.ca/cic/datasets/ids-2017.html)
- UNSW-NB15 was evaluated using the named original partitions from a pinned mirror because the publisher's download redirected to Microsoft sign-in. Use the author terms for academic research and seek agreement for commercial use. [Publisher](https://research.unsw.edu.au/projects/unsw-nb15-dataset) · [Catalog record](https://doi.org/10.26190/5d7ac5b1e8485)
- CIC-UNSW-NB15 is a relabeled augmentation with separate citation and provenance guidance. Its official download form also returned a server error. [Publisher](https://www.unb.ca/cic/datasets/cic-unsw-nb15.html)

The reproducible academic workflow acquires only the two checksummed CSV partitions and verifies 45 fields, row counts, numeric ranges, row IDs, and label-family consistency. The downloader tries the pinned original-name Git LFS copy and a byte-identical pinned mirror. Local files use the names `train.csv` and `test.csv`. They contain 82,332 training and 175,341 testing rows, in reverse order from the counts on the publisher's overview. The raw and prepared rows remain under ignored `data/`. The public demonstration uses a separate synthetic generator.

```sh
docker compose run --rm --no-deps -v "${PWD}:/src" -e PYTHONPATH=/src -w /src api python -m scripts.unsw_data --download
docker compose run --rm --no-deps -v "${PWD}:/src" -e PYTHONPATH=/src -w /src api python -m scripts.train_unsw
docker compose run --rm --no-deps -v "${PWD}:/src:ro" -e PYTHONPATH=/src -e THREATLENS_RESEARCH=1 -e MPLCONFIGDIR=/tmp/matplotlib -w /src api python scripts/notebook_check.py
```

The Polars converter remains available for independently authorized CSVs. Headerless inputs require the publisher's headers. Supply the real time format and timezone when the source provides timestamps. Untimestamped flows can be used for research. The event API requires a genuine UTC timestamp.

```sh
python scripts/prepare_flows.py unsw data/raw/UNSW_NB15_training-set.csv data/processed/unsw-train.csv
```

See the [analytical case study](CASE_STUDY.md) for provenance, methods, decision tradeoffs and references.
