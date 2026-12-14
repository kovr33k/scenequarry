"""Opt-in real provider smoke checks; never prints credentials or downloads video."""

import os
import time

from . import providers


def live_checks():
    results = []
    for name in ("commons", "nasa", "pexels", "pixabay", "youtube"):
        key = providers.KEYS.get(name)
        if key and not os.getenv(key):
            results.append({"provider": name, "status": "not_tested_missing_key", "env_key": key})
            continue
        start = time.monotonic()
        try:
            rows = providers.search(name, "earth", 1)
            result = {
                "provider": name,
                "status": "search_ok" if rows else "search_ok_empty",
                "count": len(rows),
            }
            if rows and name != "youtube":
                fresh = providers.refresh(rows[0])
                result["refresh"] = "media_url_available" if fresh.get("media_url") else "no_media_url"
            result["seconds"] = round(time.monotonic() - start, 3)
            results.append(result)
        except (ValueError, OSError) as error:
            # Provider/network failures: arbitrary upstream response text, timeouts,
            # DNS, etc. Never a key, only the exception class name.
            results.append(
                {
                    "provider": name,
                    "status": "failed",
                    "seconds": round(time.monotonic() - start, 3),
                    "detail": f"[{type(error).__name__}] Check the provider's configuration, connectivity and "
                    "availability; no key is shown.",
                }
            )
        except (KeyError, TypeError, AttributeError) as error:
            # Bug signatures, not provider/network trouble: keep them visibly distinct
            # so a maintainer doesn't go looking for a connectivity problem instead.
            results.append(
                {
                    "provider": name,
                    "status": "failed",
                    "seconds": round(time.monotonic() - start, 3),
                    "detail": f"[{type(error).__name__}] Unexpected internal error (bug), not a provider "
                    "configuration/connectivity problem.",
                }
            )
    return {
        "checks": results,
        "scope": "Real search with limit 1 and refresh. Does not check a full download, the existence/playback of social links or rights. May consume API quota.",
    }
