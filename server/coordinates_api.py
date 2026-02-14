import time
import requests
from typing import List, Dict

import traceback

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"


def get_coordinates(
    affiliations: List[str],
    *,
    user_agent: str = "circulatescience/1.0 (contact: gabrielalon707@gmail.com)",
    delay_seconds: float = 1.0
) -> List[Dict]:
    """
    Geocode affiliation strings using OpenStreetMap Nominatim.
    Returns a list of dicts with affiliation, lat, lon.
    Enforces 1 request/sec rate limit.
    """

    headers = {
        "User-Agent": user_agent,
        "Accept": "application/json"
    }

    results = []
    seen = set()  # dedupe to avoid duplicate API calls

    for aff in affiliations:
        print(f"aff: {aff}")
        aff = aff.strip()
        if not aff or aff in seen:
            continue

        seen.add(aff)

        params = {
            "q": aff,
            "format": "json",
            "limit": 1
        }

        try:
            response = requests.get(
                NOMINATIM_URL,
                params=params,
                headers=headers,
                timeout=15
            )
            response.raise_for_status()
            data = response.json()
            print(f"url for coordinates search:{NOMINATIM_URL}")
            print(f"data from coordinates function:{data}")

            if data:
                best = data[0]
                results.append({
                    "affiliation": aff,
                    "lat": float(best["lat"]),
                    "lon": float(best["lon"])
                })
            else:
                results.append({
                    "affiliation": aff,
                    "lat": None,
                    "lon": None
                })

        except Exception as e:
            traceback.print_exc()
            print(e)
            print("EXCEPTION HIT IN COORDINATES API")
            results.append({
                "affiliation": aff,
                "lat": None,
                "lon": None
            })

        time.sleep(delay_seconds)  # enforce 1 req/sec

    return results
