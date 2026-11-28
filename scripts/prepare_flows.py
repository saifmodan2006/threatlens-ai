"""Convert already-authorized research flow CSVs into normalized research rows."""
import argparse
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import polars as pl


def field(frame, *aliases):
    for name in aliases:
        if name in frame.columns:
            return pl.col(name).cast(pl.Float64, strict=False)
    raise ValueError(f"Missing required feature. Expected one of {aliases}")


def prepare(path, family, timestamp_format=None, local_zone="UTC"):
    frame = pl.read_csv(path, infer_schema=False)
    frame = frame.rename({name:name.strip().lower() for name in frame.columns})
    if family in {"cic2017", "cic-unsw"}:
        byte_expr = field(frame,"total length of fwd packets","totlen fwd pkts") + field(frame,"total length of bwd packets","totlen bwd pkts")
        packet_expr = field(frame,"total fwd packets","tot fwd pkts") + field(frame,"total backward packets","tot bwd pkts")
        duration = field(frame,"flow duration") / 1_000_000
        label = (pl.col("label").str.strip_chars().str.to_lowercase().is_in(["benign", "normal", "0"]).not_()).cast(pl.Int32)
    else:
        byte_expr = field(frame,"sbytes") + field(frame,"dbytes")
        packet_expr = field(frame,"spkts","spkts ") + field(frame,"dpkts")
        duration = field(frame,"dur")
        label = pl.col("label").cast(pl.Int32,strict=False)
    if "timestamp" in frame.columns:
        if not timestamp_format:
            raise ValueError("An explicit --timestamp-format is required for the timestamp column")
        stamp = pl.col("timestamp").str.to_datetime(format=timestamp_format,strict=False).dt.replace_time_zone(local_zone,
                                                                                       ambiguous="null",non_existent="null").dt.convert_time_zone("UTC")
    elif "stime" in frame.columns:
        stamp = pl.from_epoch(pl.col("stime").cast(pl.Int64,strict=False),time_unit="s").dt.replace_time_zone("UTC")
    else:
        stamp = pl.lit(None,dtype=pl.Datetime(time_zone="UTC"))
    frame = frame.select(stamp.alias("timestamp"),byte_expr.alias("bytes"),packet_expr.alias("packets"),
                         duration.alias("duration"),label.alias("research_label"))
    # Keep null timestamps for capture-group research. Upload requires genuine UTC event time.
    return frame.filter(pl.all_horizontal(*(pl.col(k).is_finite() & (pl.col(k) >= 0) for k in ("bytes","packets","duration")),
                                          pl.col("research_label").is_in([0,1])).with_columns(
        pl.col("bytes").cast(pl.Int64),pl.col("packets").cast(pl.Int64),pl.lit("network_flow").alias("category"),
        pl.lit(Path(path).stem).alias("capture_group"))


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("family", choices=["cic2017","unsw","cic-unsw"])
    args.add_argument("input", type=Path)
    args.add_argument("output", type=Path)
    args.add_argument("--timestamp-format")
    args.add_argument("--timezone", default="UTC")
    config = args.parse_args()
    table = prepare(config.input,config.family,config.timestamp_format,config.timezone)
    config.output.parent.mkdir(parents=True,exist_ok=True)
    table.write_csv(config.output)
    print(f"prepared={len(table)} missing_timestamps={table['timestamp'].null_count()} input={config.input.name}")


if __name__ == "__main__":
    main()
