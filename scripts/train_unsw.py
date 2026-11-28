"""Train and evaluate defensive flow classifiers on the named UNSW-NB15 partitions."""

import argparse
import hashlib
import json
from importlib.metadata import version
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, confusion_matrix, precision_recall_curve, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler
from xgboost import DMatrix, XGBClassifier

from apps.api.model_drift import compare, reference
from scripts.unsw_data import CATEGORICAL, PARTITIONS, describe_partition, load_partition

SEED = 43
RECIPE = "unsw-defensive-v1"
MIN_RECALL = 0.85
NUMERIC = tuple(
    "dur spkts dpkts sbytes dbytes rate sttl dttl sload dload sloss dloss sinpkt dinpkt sjit djit "
    "swin dwin tcprtt synack ackdat smean dmean trans_depth response_body_len".split()
)
BASE_FEATURES = ("dur", "total_bytes", "total_packets")


def flow_features(data):
    features = data.loc[:, [*NUMERIC, *CATEGORICAL]].copy()
    features["total_bytes"] = data.sbytes + data.dbytes
    features["total_packets"] = data.spkts + data.dpkts
    features["reply_byte_share"] = data.dbytes / features.total_bytes.clip(lower=1)
    features["reply_packet_share"] = data.dpkts / features.total_packets.clip(lower=1)
    return features


def encoder(features, category=True):
    number_columns = [column for column in features if column not in CATEGORICAL]
    transforms = [("num", make_pipeline(FunctionTransformer(np.log1p, feature_names_out="one-to-one"),
                                        StandardScaler()), number_columns)]
    if category:
        transforms.append(("cat", OneHotEncoder(handle_unknown="ignore", min_frequency=4, sparse_output=False), list(CATEGORICAL)))
    return ColumnTransformer(transforms, verbose_feature_names_out=False)


def flow_keys(features):
    return pd.util.hash_pandas_object(features, index=False)


def validation_split(x, labels):
    groups = flow_keys(x)
    splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
    fit, validation = next(splitter.split(x, labels, groups))
    for partition in (fit, validation):
        if set(labels.iloc[partition]) != {0, 1}:
            raise ValueError("Each internal partition must include both classes")
    return fit, validation


def operating_point(labels, scores):
    precision, recall, thresholds = precision_recall_curve(labels, scores)
    precision, recall = precision[:-1], recall[:-1]
    f1 = 2 * precision * recall / np.maximum(precision + recall, np.finfo(float).eps)
    feasible = np.flatnonzero(recall >= MIN_RECALL)
    winner = max(feasible, key=lambda i: (f1[i], precision[i], thresholds[i]))
    return float(thresholds[winner])


def metrics(labels, scores, threshold):
    tn, fp, fn, tp = map(int, confusion_matrix(labels, scores >= threshold, labels=[0, 1]).ravel())
    precision = tp / (tp + fp) if tp + fp else 0
    recall = tp / (tp + fn) if tp + fn else 0
    return {"precision": precision, "recall": recall, "f1": 2 * precision * recall / (precision + recall) if tp else 0,
            "false_positive_rate": fp / (fp + tn) if fp + tn else None,
            "average_precision": float(average_precision_score(labels, scores)),
            "roc_auc": float(roc_auc_score(labels, scores)), "confusion": [[tn, fp], [fn, tp]]}


def drift_reference(features):
    return reference({name: features[name].to_numpy() for name in features.select_dtypes(include="number")})


def drift(baseline, features):
    return compare(baseline, {name: features[name].to_numpy() for name in baseline})


def tree_shap(preprocessor, model, holdout):
    sample = holdout.sample(n=min(1024, len(holdout)), random_state=SEED)
    matrix = DMatrix(preprocessor.transform(sample))
    booster = model.get_booster()
    contributions = booster.predict(matrix, pred_contribs=True)
    margin = booster.predict(matrix, output_margin=True)
    names = preprocessor.get_feature_names_out()
    error = float(np.max(np.abs(contributions.sum(axis=1) - margin)))
    if error > 1e-3:
        raise ValueError("TreeSHAP contributions did not reconstruct the prediction margin")
    ranking = sorted(zip(names, np.abs(contributions[:, :-1]).mean(axis=0)), key=lambda pair: -pair[1])[:15]
    return {"method": "XGBoost TreeSHAP, raw log-odds", "sample_rows": len(sample), "maximum_additivity_error": error,
            "features": [{"feature": name, "mean_absolute_shap": float(value)} for name, value in ranking]}


def probability(model, matrix):
    return model.predict_proba(matrix)[:, 1]


def train(source, output):
    development = load_partition(source, "train")
    x, y = flow_features(development), development.label
    fit, valid = validation_split(x, y)
    preprocessor = encoder(x).fit(x.iloc[fit])
    base = encoder(BASE_FEATURES, category=False).fit(x.iloc[fit].loc[:, list(BASE_FEATURES)])
    full_fit, full_valid = preprocessor.transform(x.iloc[fit]), preprocessor.transform(x.iloc[valid])
    basic_fit = base.transform(x.iloc[fit].loc[:, list(BASE_FEATURES)])
    basic_valid = base.transform(x.iloc[valid].loc[:, list(BASE_FEATURES)])
    labels, validation_labels = y.iloc[fit], y.iloc[valid]
    balance = float(labels.eq(0).sum() / labels.eq(1).sum())

    def gradient_boosting():
        return XGBClassifier(n_estimators=200, max_depth=6, learning_rate=0.10, subsample=0.85,
                             colsample_bytree=0.85, random_state=SEED, n_jobs=4,
                             scale_pos_weight=balance, tree_method="hist")

    models = {
        "Majority baseline": DummyClassifier(strategy="most_frequent"),
        "Logistic regression": LogisticRegression(class_weight="balanced", max_iter=600, random_state=SEED),
        "Random forest": RandomForestClassifier(n_estimators=110, max_depth=14, min_samples_leaf=4,
                                                class_weight="balanced_subsample", random_state=SEED, n_jobs=4),
        "XGBoost, basic features": gradient_boosting(),
        "XGBoost, expanded features": gradient_boosting(),
    }
    basic_name = "XGBoost, basic features"
    comparison = []
    for name, model in models.items():
        fit_matrix, validation_matrix = (basic_fit, basic_valid) if name == basic_name else (full_fit, full_valid)
        model.fit(fit_matrix, labels)
        score = probability(model, validation_matrix)
        threshold = 0.5 if name == "Majority baseline" else operating_point(validation_labels, score)
        comparison.append({"model": name, "threshold": threshold, "validation": metrics(validation_labels, score, threshold)})
        print(f"Fitted {name}", flush=True)
    selected = max(comparison, key=lambda row: (row["validation"]["f1"], row["validation"]["average_precision"]))

    # Open the official holdout only after model and threshold selection are complete.
    test = load_partition(source, "test")
    holdout, test_labels = flow_features(test), test.label
    expanded_test = preprocessor.transform(holdout)
    basic_test = base.transform(holdout.loc[:, list(BASE_FEATURES)])
    seen = flow_keys(holdout).isin(flow_keys(x))
    for row in comparison:
        matrix = basic_test if row["model"] == basic_name else expanded_test
        score = probability(models[row["model"]], matrix)
        row["test"] = metrics(test_labels, score, row["threshold"])
        row["test_at_half"] = metrics(test_labels, score, 0.5)
        row["novel_flow_test"] = metrics(test_labels.loc[~seen], score[~seen], row["threshold"])

    winner = models[selected["model"]]
    winning_matrix = basic_test if selected["model"] == basic_name else expanded_test
    winning_encoder = base if selected["model"] == basic_name else preprocessor
    flagged = probability(winner, winning_matrix) >= selected["threshold"]
    family = (test.assign(flagged=flagged).groupby("attack_cat", sort=True).flagged.agg(["size", "sum"]))
    benign = full_fit[labels.to_numpy() == 0]
    rng = np.random.default_rng(SEED)
    sample = benign[rng.choice(len(benign), size=min(6000, len(benign)), replace=False)]
    anomaly = IsolationForest(n_estimators=80, random_state=SEED, n_jobs=4).fit(sample)
    anomaly_score = -anomaly.score_samples(expanded_test)
    baseline = drift_reference(x.iloc[fit])
    libraries = {library: version(library) for library in ("numpy", "pandas", "scikit-learn", "xgboost")}
    identity = hashlib.sha256(json.dumps([RECIPE, SEED, PARTITIONS, libraries], sort_keys=True).encode()).hexdigest()[:12]
    report = {
        "dataset": "UNSW-NB15 academic research flows",
        "version": f"{RECIPE}-{identity}", "seed": SEED, "libraries": libraries,
        "partitions": {"train": describe_partition(development, "train"), "test": describe_partition(test, "test"),
                       "fit_rows": len(fit), "validation_rows": len(valid), "test_feature_twins": int(seen.sum()),
                       "novel_test_rows": int((~seen).sum())},
        "threshold_policy": {"validation_minimum_recall": MIN_RECALL, "objective": "highest F1, then precision"},
        "features": list(x.columns), "selected": selected["model"], "comparison": comparison,
        "flagged_by_family": {name: {"rows": int(row["size"]), "flagged": int(row["sum"])} for name, row in family.iterrows()},
        "anomaly": {"model": "benign-only Isolation Forest", "fit_sample_rows": len(sample),
                    "test_average_precision": float(average_precision_score(test_labels, anomaly_score))},
        "shap": tree_shap(preprocessor, models["XGBoost, expanded features"], holdout),
        "drift": {"baseline": "fit partition", "observations": "named test partition", "diagnostics": drift(baseline, holdout)},
    }
    output.mkdir(parents=True, exist_ok=True)
    artifact = {"model": winner, "encoder": winning_encoder, "threshold": selected["threshold"],
                "version": report["version"], "drift_reference": baseline}
    joblib.dump(artifact, output / f"{report['version']}.joblib", compress=3)
    (output / "results.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("data/raw/unsw-nb15"))
    parser.add_argument("--output", type=Path, default=Path("data/processed/unsw-nb15"))
    args = parser.parse_args()
    result = train(args.input, args.output)
    print(f"{result['version']} selected {result['selected']}")
