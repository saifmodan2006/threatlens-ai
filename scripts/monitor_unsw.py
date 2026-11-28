"""Compare authorized observations to an UNSW model's saved feature distribution."""

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd

from scripts.train_unsw import drift, flow_features


def measure(artifact, observations):
    features = flow_features(observations)
    numeric = features.select_dtypes(include="number").to_numpy()
    if len(features) < 200 or not np.isfinite(numeric).all() or (numeric < 0).any() or features.isna().any().any():
        raise ValueError("Use at least 200 complete flows with finite nonnegative measurements")
    return {"model_version": artifact["version"], "rows": len(features),
            "diagnostics": drift(artifact["drift_reference"], features)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path, help="Locally generated trusted model artifact")
    parser.add_argument("observations", type=Path, help="Authorized CSV of current flow measurements")
    args = parser.parse_args()
    print(json.dumps(measure(joblib.load(args.artifact), pd.read_csv(args.observations)), indent=2))
