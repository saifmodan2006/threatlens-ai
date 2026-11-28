# Data dictionary

| Entity | Grain | Interpretation |
|---|---|---|
| Security event | One normalized record per source fingerprint | `timestamp` is original UTC event time. `received` and `processed` track processing. `bytes` and `packets` total both directions. `duration` uses seconds. |
| Alert | One rule or indicator finding | Includes evidence event IDs, a threshold or match value, risk factors and rule version. |
| Incident | One investigation | Groups related alerts. `created` and `resolved` refer to case workflow time. |
| Source | One named workspace feed | Fixed mode of live, replay or synthetic. |
| Asset | One registered asset name | Importance ranges from 1 to 5. Asset peak risk comes from stored events. |
| Ingestion job | One submitted batch | Counts accepted, duplicate, rejected, failed and pending rows. One rejected row may contribute multiple validation issues. |
| Prediction | One compatible event | Uncalibrated classifier score, isolation margin, model version, local explanation and amortized batch latency. |
| Report | One generated snapshot | Frozen stored observations and selected export format. |

Unknown optional fields stay null. The [event schema](../data/schemas/event.schema.json) describes normalized input. Arbitrary log payloads are discarded. A Suricata sensor event is stored in the normalized category `suricata_alert`. Synthetic and ineligible addresses are excluded from geographic attribution.
