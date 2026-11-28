import ipaddress
import os
from collections import Counter
from functools import lru_cache


@lru_cache(maxsize=1)
def reader():
    path = os.getenv("GEOIP_DATABASE_PATH")
    if not path:
        return None
    import geoip2.database
    return geoip2.database.Reader(path)


def locations(groups):
    database = reader()
    counts, unknown = Counter(), Counter()
    for value, mode, count in groups:
        if mode == "synthetic":
            unknown["synthetic"] += count
        elif not value or not ipaddress.ip_address(value).is_global or ipaddress.ip_address(value).is_multicast:
            unknown["ineligible"] += count
        elif database is None:
            unknown["unconfigured"] += count
        else:
            from geoip2.errors import AddressNotFoundError
            try:
                record = database.country(value)
                if record.country.iso_code:
                    counts[(record.country.iso_code, record.country.name)] += count
                else:
                    unknown["unknown"] += count
            except AddressNotFoundError:
                unknown["unknown"] += count
    return {"countries": [{"code": code, "name": name, "value": value} for (code, name), value in counts.most_common()],
            "excluded": dict(unknown), "configured": database is not None}
