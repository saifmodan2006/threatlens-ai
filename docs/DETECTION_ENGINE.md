# Detection and correlation

Starter rules cover repeated authentication failures, elevated outbound volume, Suricata alerts and large network flows. Count rules group by source, asset and source IP within a UTC event-time window. The grouping includes an account when available. Byte thresholds compare one flow. Repeated authentication findings include ATT&CK T1110 as a review candidate.

Severity supplies 10, 25, 45, 65 or 85 points. Additional evidence adds 2 per event up to 9. Business importance adds 2 points per level above one. Risk is capped at 100. Experimental model scores are separate.

Correlation checks asset, category, data mode and a configurable time window against open cases. Evidence retains the correlation rationale. Unknown assets start separate cases. The case retains its highest risk. Exact-match threat indicators require attribution and expiration. Review findings in context, especially shared assets where unrelated activity can overlap.
