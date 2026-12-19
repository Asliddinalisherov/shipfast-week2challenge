from __future__ import annotations

import time
from datetime import date, timedelta
from typing import Any, Callable
import requests

RETRYABLE_STATUSES = {429, 500, 502, 503, 504}


class ApiError(Exception):
    def __init__(self, status: int | None = None, message: str | None = None) -> None:
        self.status = status
        super().__init__(message or f"API request failed (status={status})")


class ApiClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        timeout: float = 2.0,
        max_retries: int = 4,
        backoff: float = 0.5,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff = backoff
        self.sleep = sleep
        self._session = requests.Session()
        self._rates_cache: dict[date, dict[str, float]] = {}

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self.base_url}{path}"
        headers = {"X-API-Key": self.api_key}
        last_status: int | None = None

        for attempt in range(self.max_retries + 1):
            try:
                resp = self._session.get(url, params=params, headers=headers, timeout=self.timeout)
            except (requests.Timeout, requests.ConnectionError):
                last_status = None
                if attempt < self.max_retries:
                    self.sleep(self.backoff * (2**attempt))
                    continue
                raise ApiError(None)

            if resp.status_code == 200:
                return resp.json()

            if resp.status_code in RETRYABLE_STATUSES:
                last_status = resp.status_code
                if attempt < self.max_retries:
                    retry_after = resp.headers.get("Retry-After")
                    wait = float(retry_after) if retry_after is not None else self.backoff * (2**attempt)
                    self.sleep(wait)
                    continue
                raise ApiError(last_status)

            raise ApiError(resp.status_code)

        raise ApiError(last_status)

    def get_rates(self, day: date | str) -> dict[str, float]:
        target = date.fromisoformat(day) if isinstance(day, str) else day
        if target in self._rates_cache:
            return self._rates_cache[target]

        for offset in range(8):  # day itself + up to 7 previous days
            probe = target - timedelta(days=offset)
            if probe in self._rates_cache:
                rates = self._rates_cache[probe]
                self._rates_cache[target] = rates
                return rates
            try:
                payload = self.get_json("/rates", params={"date": probe.isoformat()})
                rates = payload["rates"]
                self._rates_cache[probe] = rates
                self._rates_cache[target] = rates
                return rates
            except ApiError as exc:
                if exc.status == 404:
                    continue
                raise

        raise ApiError(404)

    def get_rate(self, day: date | str, currency: str) -> float:
        code = currency.strip().upper()
        if code == "USD":
            return 1.0
        rates = self.get_rates(day)
        return float(rates[code])

    def get_all_customers(self) -> list[dict[str, Any]]:
        customers: list[dict[str, Any]] = []
        page: int | None = 1
        while page is not None:
            payload = self.get_json("/customers", params={"page": page})
            customers.extend(payload.get("items", []))
            page = payload.get("next_page")
        return customers