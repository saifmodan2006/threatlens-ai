import hashlib
import ipaddress
import json
import math
import random
import re
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

SEVERITIES = ("informational", "low", "medium", "high", "critical")
CATEGORIES = ("network_flow", "auth_failure", "auth_success", "dns", "outbound", "suricata_alert")
Mode = Literal["live", "replay", "synthetic"]


class Event(BaseModel):
    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)
    timestamp: datetime
    src_ip: str | None = None
    dst_ip: str | None = None
    src_port: int | None = Field(default=None, ge=0, le=65535)
    dst_port: int | None = Field(default=None, ge=0, le=65535)
    bytes: int | None = Field(default=None, ge=0, le=2147483647)
    packets: int | None = Field(default=None, ge=0, le=2147483647)
    duration: float | None = Field(default=None, ge=0, le=1_000_000_000)
    account: str | None = Field(default=None, max_length=120)
    protocol: str = Field(default="unknown", max_length=24)
    category: Literal["network_flow", "auth_failure", "auth_success", "dns", "outbound", "suricata_alert"]
    asset: str = Field(default="Unknown asset", min_length=1, max_length=120)
    domain: str | None = Field(default=None, max_length=254, pattern=r"^[a-zA-Z0-9._-]+$")
    file_hash: str | None = Field(default=None, pattern=r"^(?:[a-fA-F0-9]{32}|[a-fA-F0-9]{40}|[a-fA-F0-9]{64})$")
    original_id: str | None = Field(default=None, max_length=100)

    @field_validator("timestamp")
    @classmethod
    def utc(cls, value):
        if value.tzinfo is None:
            raise ValueError("Timestamp must include an explicit UTC offset")
        return value.astimezone(timezone.utc)

    @field_validator("src_ip", "dst_ip")
    @classmethod
    def ip(cls, value):
        if value and "%" not in value:
            return str(ipaddress.ip_address(value))
        if value is not None:
            raise ValueError("Expected IPv4 or IPv6 without a zone")
        return value


def normalize(row):
    if not isinstance(row, dict):
        return Event.model_validate(row)
    row = {str(k).strip().lower(): (None if v == "" else v) for k, v in row.items()}
    if "event_type" in row and "category" not in row:
        flow = row.get("flow") if isinstance(row.get("flow"), dict) else {}
        def total(fields):
            items = [flow.get(field) for field in fields]
            return sum(items) if all(type(item) is int and item >= 0 for item in items) else None
        row = {
            **row, "protocol": row.get("proto") or "unknown",
            "category": {"flow": "network_flow", "alert": "suricata_alert", "dns": "dns"}.get(str(row["event_type"]), "network_flow"),
            "asset": row.get("asset") or row.get("dest_ip") or "Unknown asset",
            "dst_ip": row.get("dest_ip"), "dst_port": row.get("dest_port"),
            "duration": flow.get("age"),
            "bytes": total(("bytes_toserver", "bytes_toclient")),
            "packets": total(("pkts_toserver", "pkts_toclient")),
        }
    event = Event.model_validate(row)
    return event


def payload(event, source, mode, received, replay=None):
    fields = event.model_dump(mode="json")
    fields["timestamp"] = event.timestamp.isoformat(timespec="microseconds")
    fields["protocol"] = event.protocol.strip().lower() or "unknown"
    fields["asset"] = event.asset.strip() or "Unknown asset"
    for key in ("domain", "file_hash"):
        if fields[key]:
            fields[key] = fields[key].lower()
    details = {key: fields.pop(key) for key in ("domain", "file_hash", "original_id") if fields.get(key)}
    for key in ("domain", "file_hash", "original_id"):
        fields.pop(key, None)
    if replay:
        details["replay_session"] = replay
    identity = json.dumps([source, replay, fields, details], sort_keys=True, separators=(",", ":"))
    return dict(fields, id=hashlib.sha256(identity.encode()).hexdigest()[:32],
                fingerprint=hashlib.sha256(identity.encode()).hexdigest(), source=source, mode=mode,
                received=received, details=details)


ASSETS = ("Gateway-01", "Identity-01", "Core-Database", "Mail-Relay", "Web-Frontend", "Build-Runner")


def synthetic(count=720, seed=43, end=None):
    rng = random.Random(seed)
    end = end or datetime.now(timezone.utc)
    start = end - timedelta(hours=23, minutes=45)
    for i in range(count):
        asset_index = rng.randrange(len(ASSETS))
        phase = i % 120
        category = rng.choices(["network_flow", "auth_success", "dns", "outbound"], [60, 20, 15, 5])[0]
        traffic_spike = category in ("outbound", "network_flow") and rng.random() < .12
        if 60 <= phase < 68:
            category, asset_index = "auth_failure", 1
        elif 68 <= phase < 72:
            category, asset_index = "suricata_alert", 0
        timestamp = start + (end - start) * (i / max(1, count - 1))
        if category == "auth_failure":
            timestamp = start + (end - start) * ((i - phase + 60) / max(1, count - 1)) + timedelta(seconds=phase - 60)
        packet_count = max(1, round(rng.lognormvariate(3.6 + .75 * traffic_spike, 1.05)))
        size = max(40, round(packet_count * rng.lognormvariate(5.6 + 1.0 * traffic_spike, .85)))
        if category == "outbound" and traffic_spike:
            size *= 25
        yield dict(timestamp=timestamp.isoformat(), src_ip=f"192.0.2.{14 if category == 'auth_failure' else rng.randrange(1, 60)}",
                   dst_ip=f"198.51.100.{asset_index + 10}", asset=ASSETS[asset_index], category=category,
                   protocol="udp" if category == "dns" else "tcp", bytes=size, packets=packet_count,
                   duration=round(rng.lognormvariate(-.1 + .9 * traffic_spike, .95), 5),
                   account="demo-service" if category == "auth_failure" else None,
                   original_id=f"synthetic-{seed}-{i}", research_label=int(traffic_spike))
