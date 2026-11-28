"""Reference histograms and numerical population stability diagnostics."""

import numpy as np


def bin_counts(values, cuts):
    return np.bincount(np.searchsorted(cuts, values, side="right"), minlength=len(cuts) + 1)


def reference(columns):
    result = {}
    for name, values in columns.items():
        cuts = np.unique(np.quantile(values, np.arange(0.1, 1, 0.1)))
        result[name] = {"cuts": cuts.tolist(), "counts": bin_counts(values, cuts).tolist()}
    return result


def compare(baseline, observations):
    result = []
    for name, record in baseline.items():
        actual = bin_counts(observations[name], record["cuts"]) + 0.5
        expected = np.asarray(record["counts"]) + 0.5
        actual /= actual.sum()
        expected /= expected.sum()
        psi = float(((actual - expected) * np.log(actual / expected)).sum())
        result.append({"feature": name, "population_stability_index": psi, "review": psi >= 0.25})
    return sorted(result, key=lambda item: -item["population_stability_index"])
