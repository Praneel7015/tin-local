"""Shared API response handling."""

import httpx


class FetchError(Exception):
    """A message safe to include in CLI output and monthly reports."""


def request(client: httpx.Client, method: str, url: str, **kwargs) -> dict:
    # Bing URLs contain the key. Never propagate request URLs or error bodies.
    operation = url.rsplit("/", 1)[-1]
    try:
        response = client.request(method, url, **kwargs)
        if not response.is_success:
            raise FetchError(f"{operation} returned HTTP {response.status_code}")
        data = response.json()
    except httpx.RequestError as exc:
        raise FetchError(f"{operation} failed ({type(exc).__name__})") from None
    except ValueError:
        raise FetchError(f"{operation} returned invalid JSON") from None
    if not isinstance(data, dict) or "error" in data or "ErrorCode" in data:
        raise FetchError(f"{operation} returned an unexpected response")
    return data
