"""Acquire and validate the original named UNSW-NB15 research partitions."""

import argparse
import hashlib
import json
import tempfile
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen

import numpy as np
import pandas as pd

PUBLISHER = "https://research.unsw.edu.au/projects/unsw-nb15-dataset"
CATALOG = "https://doi.org/10.26190/5d7ac5b1e8485"
MIRROR = "https://huggingface.co/datasets/Mireu-Lab/UNSW-NB15"
REVISION = "3eb02c4a0a29866b7abcb5ef77c45cf4fcc8f6b0"
LFS_REPOSITORY = "jamshaid120/UNSW_NB15-Complete-dataset"
LFS_REVISION = "161024104f19eea98b5c9aba0499a8fcb867ba1d"
PARTITIONS = {
    "train": ("UNSW_NB15_training-set.csv", 82_332, "734fe6642edf758f7c94d7d9149426b49d202fe8e7bf0bef47392489c3c0a559"),
    "test": ("UNSW_NB15_testing-set.csv", 175_341, "bec7dd5ec88dc2a0ccc7a07879d338395ed7421750f675fd0339e07dfe0648fa"),
}
CATEGORIES = ("Normal", "Analysis", "Backdoor", "DoS", "Exploits", "Fuzzers", "Generic", "Reconnaissance", "Shellcode", "Worms")
CATEGORICAL = ("proto", "service", "state")
SCHEMA = tuple(
    "id dur proto service state spkts dpkts sbytes dbytes rate sttl dttl sload dload sloss dloss "
    "sinpkt dinpkt sjit djit swin stcpb dtcpb dwin tcprtt synack ackdat smean dmean trans_depth "
    "response_body_len ct_srv_src ct_state_ttl ct_dst_ltm ct_src_dport_ltm ct_dst_sport_ltm "
    "ct_dst_src_ltm is_ftp_login ct_ftp_cmd ct_flw_http_mthd ct_src_ltm ct_srv_dst is_sm_ips_ports attack_cat label".split()
)


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def acquire(directory):
    directory.mkdir(parents=True, exist_ok=True)
    for name, (official, _, expected) in PARTITIONS.items():
        destination = directory / f"{name}.csv"
        if destination.exists():
            if digest(destination) != expected:
                raise ValueError(f"Existing file does not match the pinned dataset: {destination}")
            continue
        urls = (
            f"https://media.githubusercontent.com/media/{LFS_REPOSITORY}/{LFS_REVISION}/{official}",
            f"{MIRROR}/resolve/{REVISION}/{name}.csv",
        )
        with tempfile.TemporaryDirectory(dir=directory) as temporary:
            path = Path(temporary) / destination.name
            failures = []
            for url in urls:
                try:
                    with urlopen(url, timeout=20) as response, path.open("wb") as output:
                        while block := response.read(1024 * 1024):
                            output.write(block)
                            if output.tell() > 40 * 1024 * 1024:
                                raise ValueError("Dataset partition exceeds its expected size")
                    if digest(path) != expected:
                        raise ValueError("Partition checksum mismatch")
                except (OSError, HTTPException, ValueError) as error:
                    failures.append(type(error).__name__)
                    continue
                path.replace(destination)
                break
            else:
                raise RuntimeError(f"Both pinned downloads failed for {official}: {', '.join(failures)}")


def load_partition(directory, name):
    official, count, expected = PARTITIONS[name]
    path = directory / f"{name}.csv"
    if digest(path) != expected:
        raise ValueError(f"Checksum mismatch for {path}")
    data = pd.read_csv(path)
    if tuple(data.columns) != SCHEMA or len(data) != count:
        raise ValueError(f"Unexpected shape for {official}: {data.shape}")
    if data.isna().any().any() or not data.id.is_unique or set(data.label) != {0, 1}:
        raise ValueError(f"Missing cells, repeated row IDs, or invalid binary labels in {official}")
    numeric = data.drop(columns=[*CATEGORICAL, "attack_cat"]).to_numpy()
    if not np.isfinite(numeric).all() or (numeric < 0).any():
        raise ValueError(f"Invalid numeric values in {official}")
    if not set(data.attack_cat) <= set(CATEGORIES) or not (data.label.eq(0) == data.attack_cat.eq("Normal")).all():
        raise ValueError(f"Attack families disagree with binary labels in {official}")
    return data


def describe_partition(data, name):
    official, count, sha = PARTITIONS[name]
    return {
        "original_filename": official, "rows": count, "columns": len(data.columns), "sha256": sha,
        "classes": {str(key): int(value) for key, value in data.label.value_counts().sort_index().items()},
        "attack_families": data.attack_cat.value_counts().sort_index().to_dict(),
        "missing_cells": int(data.isna().sum().sum()),
        "duplicate_rows_excluding_id": int(data.drop(columns="id").duplicated().sum()),
    }


def prepare(directory, output):
    manifest = {"publisher": PUBLISHER, "catalog": CATALOG, "mirror": MIRROR, "mirror_revision": REVISION,
                "lfs_repository": LFS_REPOSITORY, "lfs_revision": LFS_REVISION,
                "partitions": {name: describe_partition(load_partition(directory, name), name) for name in PARTITIONS}}
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="Download the pinned files for academic research")
    parser.add_argument("--input", type=Path, default=Path("data/raw/unsw-nb15"))
    parser.add_argument("--manifest", type=Path, default=Path("data/processed/unsw-nb15/manifest.json"))
    args = parser.parse_args()
    if args.download:
        acquire(args.input)
    result = prepare(args.input, args.manifest)
    print(json.dumps(result, indent=2))
