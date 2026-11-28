# Machine learning

The offline [UNSW-NB15 case study](CASE_STUDY.md) contains academic research evaluation, model selection, the independent novel-flow check, TreeSHAP and drift results. The research model is versioned independently and can be monitored with `python -m scripts.monitor_unsw ARTIFACT OBSERVATIONS.csv`. The runtime recipe below uses the original synthetic feature contract.

The current runtime recipe stores reference deciles as `network-v2`. ML Laboratory compares up to 5,000 recent compatible flows scoped to the workspace and selected telemetry mode. It requires 200 observations and marks PSI at or above 0.25 for review. An older model can still score events. It needs retraining through the current recipe to supply a drift reference. This measure tracks feature distribution, and accuracy still requires labels.

`python -m apps.api.ml` trains the majority baseline, logistic regression, random forest, XGBoost and Isolation Forest. The earliest 60% of compatible flows train classifiers, the next 20% select the model and the latest 20% hold out evaluation. Only bytes, packets and duration contribute to inference. The label identifies a controlled synthetic volume regime.

The evaluated run selected logistic regression. On 707 held-out flows, average precision was 0.608, ROC-AUC 0.890, F1 0.538, precision 0.394, recall 0.845 and false-positive rate 17.5%. The confusion matrix was 514 TN, 109 FP, 13 FN and 71 TP. Isolation Forest average precision was 0.349. [Full measured results](model-results.json)

The model lab shows permutation importance and local marginal score changes from replacing one feature with the benign training median. Scores are uncalibrated. The worker skips incompatible rows and uses batched inference. Live inference requires explicit configuration. Train and load trusted local Joblib artifacts only. SHAP, formal drift monitoring and real-corpus evaluation remain open.
