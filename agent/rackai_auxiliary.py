"""Strict route for auxiliary inference through Sidecar's Shared Bridge."""

BASE_URL = "http://127.0.0.1:18102/v1"
MODEL = "rackai-service"
API_KEY = "no-key-required"
API_MODE = "chat_completions"


def local_route(config):
    """Return a trusted route when opted in, or fail closed on invalid config."""
    if config.get("local_only") is not True:
        return None
    expected = {"provider": "custom", "model": MODEL, "base_url": BASE_URL,
                "api_key": API_KEY, "api_mode": API_MODE}
    if any(config.get(key) != value for key, value in expected.items()):
        raise ValueError("RackAI local-only auxiliary requires the Shared Bridge route")
    return expected


def is_bridge_contention(status):
    """Provider capacity and reservation contention can be retried locally."""
    return status in (409, 429)
