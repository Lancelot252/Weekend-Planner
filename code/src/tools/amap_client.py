from __future__ import annotations

from typing import Any

import httpx

from ..config import AmapConfig


class AmapAPIError(RuntimeError):
    pass


class AmapClient:
    def __init__(self, config: AmapConfig):
        self.config = config

    def request(self, path: str, params: dict[str, Any]) -> dict:
        if not self.config.is_configured:
            raise AmapAPIError("Amap API key is not configured")
        query = {key: value for key, value in params.items() if value not in (None, "")}
        query["key"] = self.config.api_key
        url = f"{self.config.base_url.rstrip('/')}/{path.lstrip('/')}"
        try:
            with httpx.Client(timeout=self.config.timeout_seconds, trust_env=False) as client:
                response = client.get(url, params=query)
                response.raise_for_status()
                payload = response.json()
        except httpx.HTTPError as exc:
            raise AmapAPIError(f"Amap request failed: {exc}") from exc
        except ValueError as exc:
            raise AmapAPIError("Amap response is not valid JSON") from exc

        status = str(payload.get("status", "1"))
        infocode = str(payload.get("infocode", "10000"))
        if status != "1" or infocode not in {"10000", ""}:
            info = payload.get("info") or "unknown error"
            raise AmapAPIError(f"Amap API error {infocode}: {info}")
        return payload

    def _request_with_fallback(
        self,
        primary_path: str,
        primary_params: dict[str, Any],
        fallback_path: str,
        fallback_params: dict[str, Any],
    ) -> dict:
        primary_error: AmapAPIError | None = None
        try:
            return self.request(primary_path, primary_params)
        except AmapAPIError as exc:
            primary_error = exc
        try:
            return self.request(fallback_path, fallback_params)
        except AmapAPIError:
            if primary_error is not None:
                raise primary_error
            raise

    def dispatch(self, payload: dict[str, Any]) -> dict:
        action = str(payload.get("action") or "").strip()
        params = dict(payload.get("params") or {})
        if action == "district":
            return self.district(**params)
        if action == "geocode":
            return self.geocode(**params)
        if action == "regeocode":
            return self.regeocode(**params)
        if action == "poi_search":
            return self.poi_search(**params)
        if action == "poi_around":
            return self.poi_around(**params)
        if action == "poi_detail":
            return self.poi_detail(**params)
        if action == "weather":
            return self.weather(**params)
        if action == "driving":
            return self.driving(**params)
        if action == "walking":
            return self.walking(**params)
        raise ValueError("action must be one of district/geocode/regeocode/poi_search/poi_around/poi_detail/weather/driving/walking")

    def district(self, keywords: str | None = None, subdistrict: int = 0, extensions: str = "base") -> dict:
        return self.request(
            "/v3/config/district",
            {"keywords": keywords, "subdistrict": subdistrict, "extensions": extensions},
        )

    def geocode(self, address: str, city: str | None = None) -> dict:
        return self.request("/v3/geocode/geo", {"address": address, "city": city})

    def regeocode(self, location: str, extensions: str = "base") -> dict:
        return self.request("/v3/geocode/regeo", {"location": location, "extensions": extensions})

    def poi_search(
        self,
        keywords: str,
        city: str | None = None,
        types: str | None = None,
        location: str | None = None,
        offset: int = 10,
        page: int = 1,
        extensions: str = "base",
    ) -> dict:
        return self.request(
            "/v3/place/text",
            {
                "keywords": keywords,
                "city": city,
                "types": types,
                "location": location,
                "offset": offset,
                "page": page,
                "extensions": extensions,
            },
        )

    def poi_around(
        self,
        location: str,
        keywords: str | None = None,
        types: str | None = None,
        radius: int = 1500,
        offset: int = 10,
        page: int = 1,
        extensions: str = "base",
    ) -> dict:
        return self.request(
            "/v3/place/around",
            {
                "location": location,
                "keywords": keywords,
                "types": types,
                "radius": radius,
                "offset": offset,
                "page": page,
                "extensions": extensions,
            },
        )

    def poi_detail(self, id: str, extensions: str = "all", show_fields: str | None = "business,tel") -> dict:
        return self._request_with_fallback(
            "/v5/place/detail",
            {"id": id, "show_fields": show_fields},
            "/v3/place/detail",
            {"id": id, "extensions": extensions},
        )

    def weather(self, city: str, extensions: str = "base") -> dict:
        return self.request("/v3/weather/weatherInfo", {"city": city, "extensions": extensions})

    def driving(
        self,
        origin: str,
        destination: str,
        extensions: str = "base",
        strategy: str | None = None,
        show_fields: str | None = "cost,navi,polyline",
    ) -> dict:
        return self._request_with_fallback(
            "/v5/direction/driving",
            {"origin": origin, "destination": destination, "strategy": strategy, "show_fields": show_fields},
            "/v3/direction/driving",
            {"origin": origin, "destination": destination, "extensions": extensions, "strategy": strategy},
        )

    def walking(
        self,
        origin: str,
        destination: str,
        isindoor: int = 0,
        show_fields: str | None = "navi,polyline",
    ) -> dict:
        return self._request_with_fallback(
            "/v5/direction/walking",
            {"origin": origin, "destination": destination, "isindoor": isindoor, "show_fields": show_fields},
            "/v3/direction/walking",
            {"origin": origin, "destination": destination},
        )
