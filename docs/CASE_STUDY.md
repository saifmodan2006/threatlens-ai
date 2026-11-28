# From captured flows to a defensible triage threshold

**Decision.** A security operations team needs an initial queue for unusual connections under an explicit recall constraint. This study tests whether directional network-flow measurements improve the queue over duration, total bytes and total packets alone.

## Acquisition and quality

UNSW's Cyber Range generated the network traffic underlying UNSW-NB15. The activity combines lab normal traffic and deliberately generated attack behavior. The named source files were acquired from the [pinned mirror](https://huggingface.co/datasets/Mireu-Lab/UNSW-NB15/tree/3eb02c4a0a29866b7abcb5ef77c45cf4fcc8f6b0) after the publisher endpoint required a sign-in. Both SHA-256 values matched the original filenames' Git LFS object IDs in an [independent pinned copy](https://github.com/jamshaid120/UNSW_NB15-Complete-dataset/tree/161024104f19eea98b5c9aba0499a8fcb867ba1d). The [publisher terms](https://research.unsw.edu.au/projects/unsw-nb15-dataset) govern academic use. The raw files and trained artifact are excluded from the repository.

| Quality check | Named training file | Named test file |
|---|---:|---:|
| Rows | 82,332 | 175,341 |
| Fields | 45 | 45 |
| Normal / attack rows | 37,000 / 45,332 | 56,000 / 119,341 |
| Missing cells | 0 | 0 |
| Repeated rows beyond first, excluding ID | 26,387 | 67,601 |

The files differ from the order of counts in the publisher's web summary. File names determine the partitions. Validation checks the original headers, hashes, numeric fields, unique IDs and binary-label agreement with the attack family. The dash in the service field means unknown service and is retained as a category. Duplicate rows and missing cells are measured independently.

## Transformation and analysis

1. Keep 32 inputs covering directional bytes and packets, timing, TTL, payload sizes, transport state, protocol and service. Exclude class labels, row IDs, TCP sequence numbers and capture-context counters.
2. Split the named development file into 65,866 fitting and 16,466 validation flows. Group exact expanded feature vectors so repeats cannot span the fitting and validation partitions. Fit preprocessing and class weights on the fitting rows.
3. Select thresholds by validation F1 with minimum recall of 85%. Select the classifier by validation F1 with average precision as a tie-breaker. Open the named holdout for scoring after selection.
4. Retain all 175,341 named test observations for the primary report. Also report the 108,928 whose expanded vectors did not appear in the development file. The other 66,413 are a property of the corpus and can make the primary estimate optimistic.

The [nine notebooks](../notebooks) reproduce provenance, cleaning, exploration, descriptive statistics, feature engineering, model comparison, anomaly detection, evaluation and a SQL analysis of protocol and service. The SQL analysis excludes groups with fewer than 250 training flows. These are observations from a lab and do not estimate production incident prevalence.

| Largest labeled-attack groups in the SQL output | Training flows | Attack-labeled flows | Observed attack share |
|---|---:|---:|---:|
| UDP / DNS | 21,352 | 18,284 | 85.63% |
| TCP / unknown service | 29,332 | 8,039 | 27.41% |
| TCP / HTTP | 8,287 | 4,274 | 51.57% |

The high DNS share makes service useful on this dataset and also raises the risk of the classifier relying on the lab's traffic mix. Validate by service and sensor when collecting local evidence. Review the unknown-service group separately because it was the largest eligible flow group.

## Results

| Model | Test precision | Test recall | Test F1 | Test FPR | Novel-flow F1 |
|---|---:|---:|---:|---:|---:|
| Majority baseline | 68.06% | 100.00% | 0.8100 | 100.00% | 0.6936 |
| Logistic regression | 96.28% | 87.92% | 0.9191 | 7.25% | 0.8466 |
| Random forest | 98.22% | 88.22% | 0.9295 | 3.40% | 0.8780 |
| XGBoost, basic features | 97.07% | 86.50% | 0.9148 | 5.57% | 0.8478 |
| **XGBoost, expanded features** | **97.67%** | **89.64%** | **0.9348** | **4.56%** | **0.8924** |

The selected threshold was 0.4047. Relative to the three-feature XGBoost, the expanded features improved precision by 0.60 points, recall by 3.14 points, F1 by 0.0200 and false-positive rate by 1.01 points. Relative to the same expanded model at threshold 0.50, the tuned threshold recovered 2,106 more attacks and added 639 false positives. Average precision was 0.9928. A benign-only Isolation Forest scored 0.7199 average precision. [Raw aggregate results](unsw-nb15-results.json)

TreeSHAP on 1,024 fixed test rows ranked source TTL, DNS service and source bytes highest by mean absolute contribution to the log-odds. Source TTL and service can encode capture-specific cues. Rate and source inter-packet time led the population shift check at PSI 0.136 and 0.123. The rough review threshold was 0.25. PSI screens for distribution shifts and cannot measure accuracy without labels.

## Analyst and business implications

- The model recovered 8,431 of 18,184 Fuzzers flows and 626 of 1,133 Shellcode flows. Keep independent rules and representative labeled review for weak families before changing the triage process.
- Random forest produced a lower false-positive rate at slightly lower recall. Choose a threshold and workload limit using locally authorized validation data. At a hypothetical 1% attack prevalence, holding sensitivity and false-positive rate fixed would imply roughly 17% positive predictive value. This projection illustrates the base-rate effect and is not a field measurement.
- Monitor alerts per analyst, reviewed-alert false-positive share and time to acknowledge alongside threshold metrics. Publish separate slices for each sensor and label or sampling method. Treat changes in protocol mix and TTL as reasons to investigate before retraining.

Precision is TP/(TP+FP), recall is TP/(TP+FN), F1 is their harmonic mean, and test FPR is FP/(FP+TN). Operational reviewed-alert false-positive share uses reviewed alert outcomes and a different denominator. Average precision summarizes precision across recall thresholds. The research artifact is versioned separately from the live synthetic inference model.

## Dataset references

- Moustafa and Slay, UNSW-NB15 network dataset, MilCIS 2015. [DOI](https://doi.org/10.1109/MilCIS.2015.7348942)
- Moustafa and Slay, evaluation of network anomaly detection systems, Information Security Journal, 2016. [DOI](https://doi.org/10.1080/19393555.2015.1125974)
- Moustafa and colleagues, geometric area analysis for anomaly detection, IEEE Transactions on Big Data, 2017.
- Moustafa and colleagues, finite Dirichlet mixture models for intrusion detection, Data Analytics and Decision Support for Cybersecurity, 2017.
- Sarhan, Layeghy, Moustafa and Portmann, NetFlow datasets for network intrusion detection, BDTA/WiCON. [Preprint](https://arxiv.org/abs/2011.09144)
- Moustafa, thesis on statistical anomaly detection for large high-speed network traffic, UNSW Canberra, 2017. [Publisher bibliography](https://research.unsw.edu.au/projects/unsw-nb15-dataset)
