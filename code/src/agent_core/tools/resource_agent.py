from __future__ import annotations

from typing import Any


class ResourceAgent:
    def __init__(self, tools):
        self.tools = tools

    def search_resources(self, *, parsed, region: str, district: str) -> dict[str, Any]:
        location = parsed.location or None
        return {
            "pois": self.tools.search_pois(
                region=region,
                district=district,
                query=" ".join(parsed.activity_preferences),
                location=location,
                limit=8,
            ),
            "restaurants": self.tools.search_restaurants(
                region=region,
                district=district,
                cuisine=(parsed.diet_preferences[0] if parsed.diet_preferences else None),
                location=location,
                limit=8,
            ),
            "weather": self.tools.get_weather_forecast(region=region, district=district, time=parsed.start_time or "14:00"),
        }

