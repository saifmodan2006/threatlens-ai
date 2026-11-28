import os
import time
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np

from .telemetry import synthetic
from .model_drift import reference

FEATURES = ("bytes", "packets", "duration")
ARTIFACT = Path(os.getenv("MODEL_ARTIFACT") or "artifacts/network.joblib")


def load():
    if not ARTIFACT.is_file():
        return None
    return joblib.load(ARTIFACT)


def features(records):
    return np.log1p(np.array([[row[name] for name in FEATURES] for row in records], dtype=float))


def train(records=None, dataset="ThreatLens synthetic flows v1", label="research_label"):
    from sklearn.dummy import DummyClassifier
    from sklearn.ensemble import IsolationForest, RandomForestClassifier
    from sklearn.inspection import permutation_importance
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import (accuracy_score, average_precision_score, classification_report, confusion_matrix,
                                 f1_score, precision_recall_curve, precision_score, recall_score, roc_auc_score)
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from xgboost import XGBClassifier

    records = records if records is not None else sorted(synthetic(6000, end=datetime(2025, 1, 2, tzinfo=timezone.utc)), key=lambda row: row["timestamp"])
    records = [row for row in records if row["category"] in ("network_flow", "outbound")]
    x = features(records)
    y = np.array([row[label] for row in records], dtype=int)
    train_end, valid_end = int(len(x) * .6), int(len(x) * .8)
    for segment in (y[:train_end], y[train_end:valid_end], y[valid_end:]):
        if set(segment.tolist()) != {0, 1}:
            raise ValueError("Train, validation and test partitions must each include both classes")
    candidates = {
        "Majority baseline": DummyClassifier(strategy="most_frequent"),
        "Logistic regression": make_pipeline(StandardScaler(), LogisticRegression(class_weight="balanced", random_state=43)),
        "Random forest": RandomForestClassifier(n_estimators=90, max_depth=8, class_weight="balanced", random_state=43, n_jobs=2),
        "XGBoost": XGBClassifier(n_estimators=90, max_depth=4, learning_rate=.12, random_state=43, n_jobs=2),
    }
    comparison = []
    for name, estimator in candidates.items():
        estimator.fit(x[:train_end], y[:train_end])
        valid = x[train_end:valid_end]
        y_valid = y[train_end:valid_end]
        t0 = time.perf_counter()
        probability = estimator.predict_proba(valid)[:, 1]
        comparison.append({"name": name, "validation_pr_auc": float(average_precision_score(y_valid, probability)),
                           "validation_f1": float(f1_score(y_valid, estimator.predict(valid))),
                           "batch_ms_per_row": (time.perf_counter() - t0) * 1000 / len(valid)})
    selected = max(comparison, key=lambda row: (row["validation_pr_auc"], row["validation_f1"], -row["batch_ms_per_row"]))
    classifier = candidates[selected["name"]]
    test, labels = x[valid_end:], y[valid_end:]
    score, classes = classifier.predict_proba(test)[:, 1], classifier.predict(test)
    matrix = confusion_matrix(labels, classes, labels=[0, 1])
    tn, fp, fn, tp = matrix.ravel()
    precision, recall, _ = precision_recall_curve(labels, score)
    indices = np.unique(np.linspace(0, len(precision)-1, min(80, len(precision)), dtype=int))
    importance = permutation_importance(classifier, test, labels, scoring="average_precision", random_state=43, n_repeats=4)
    clean = x[:train_end][y[:train_end] == 0]
    isolation = IsolationForest(n_estimators=80, contamination=.08, random_state=43).fit(clean)
    center = np.median(clean, axis=0)
    artifact = {"classifier": classifier, "isolation": isolation, "center": center}
    metrics = {"accuracy": float(accuracy_score(labels, classes)), "precision": float(precision_score(labels, classes, zero_division=0)),
               "recall": float(recall_score(labels, classes)), "f1": float(f1_score(labels, classes)),
               "pr_auc": float(average_precision_score(labels, score)), "roc_auc": float(roc_auc_score(labels, score)),
               "false_positive_rate": float(fp/(fp+tn)), "confusion": matrix.tolist(),
               "class_metrics": classification_report(labels, classes, output_dict=True, zero_division=0),
               "anomaly_pr_auc": float(average_precision_score(labels, -isolation.decision_function(test)))}
    artifact["metadata"] = {"version": "network-v2", "dataset": dataset, "created": datetime.now(timezone.utc).isoformat(),
                            "selected": selected["name"], "features": FEATURES, "comparison": comparison,
                            "metrics": metrics, "test_rows": len(test), "training_rows": train_end, "seed": 43,
                            "pr_curve": [[float(recall[i]), float(precision[i])] for i in indices],
                            "importance": [{"name": key, "value": float(value)} for key, value in zip(FEATURES, importance.importances_mean)],
                            "drift_reference": reference(dict(zip(FEATURES, x[:train_end].T))),
                            "limitations": "Experimental data. Scores are uncalibrated and require human review before operational use."}
    ARTIFACT.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, ARTIFACT)
    return artifact["metadata"]


def predict_batch(artifact, rows):
    rows = [row for row in rows if all(row.get(name) is not None for name in FEATURES)]
    if not rows:
        return []
    clock = time.perf_counter()
    matrix = features(rows)
    candidates = [matrix]
    for index in range(len(FEATURES)):
        variant = matrix.copy()
        variant[:, index] = artifact["center"][index]
        candidates.append(variant)
    estimator = artifact["classifier"]
    estimates = estimator.predict_proba(np.vstack(candidates))[:, 1].reshape(len(FEATURES) + 1, len(rows))
    anomalies = artifact["isolation"].decision_function(matrix)
    latency = (time.perf_counter() - clock) * 1000 / len(rows)
    return [(row, {"score": float(score), "classifier_flag": bool(score >= .5), "anomaly_margin": float(anomaly),
                   "anomaly_flag": bool(anomaly < 0), "latency_ms": latency,
                   "explanation": [{"feature": name, "observed": row[name],
                                    "score_change_vs_training_median": float(score - estimates[i+1, index])}
                                   for i, name in enumerate(FEATURES)],
                   "method": "Replace one logged feature at a time with the benign training median. Marginal changes are neither causal nor additive."})
            for index, (row, score, anomaly) in enumerate(zip(rows, estimates[0], anomalies))]


def predict(artifact, row):
    found = predict_batch(artifact, [row])
    return found[0][1] if found else None


if __name__ == "__main__":
    import json
    print(json.dumps(train(), indent=2))
