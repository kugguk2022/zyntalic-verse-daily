"""Read-only preflight for an OpenAI-compatible chat provider."""
import http.client
import ipaddress
import json
import urllib.error
import urllib.parse
import urllib.request


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def validate_endpoint(url: str) -> bool:
    """Allow bearer requests only to HTTPS providers or an explicit HTTP loopback address."""
    try:
        endpoint = urllib.parse.urlsplit(url)
        hostname = endpoint.hostname
        # urlsplit defers port validation until the attribute is read.
        _ = endpoint.port
    except ValueError:
        return False
    if (not hostname or endpoint.username is not None or endpoint.fragment
            or any(ord(c) < 33 or ord(c) == 127 or c.isspace() for c in url)):
        return False
    if endpoint.scheme == "https":
        return True
    if endpoint.scheme != "http":
        return False
    if hostname == "localhost":
        return True
    try:
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def safe_open(request: urllib.request.Request, timeout: float = 60):
    """Send only to the configured endpoint and never follow a redirect with credentials."""
    if not validate_endpoint(request.full_url):
        raise ValueError("invalid provider endpoint")
    return urllib.request.build_opener(_NoRedirect()).open(request, timeout=timeout)


def check_provider(url: str, token: str, model: str, judge_model: str) -> list[str]:
    """Report catalogue evidence without sending a completion or logging configuration values."""
    warning = "::warning::provider: "
    # a bad endpoint clears the effective token upstream, so report the endpoint first
    if url.strip() and not validate_endpoint(url):
        return [warning + "invalid MODEL_URL for a protected catalogue request. Model IDs are unverified."]
    missing = [key for key, value in (("MODEL_URL", url), ("MODEL_TOKEN", token)) if not value.strip()]
    if missing:
        return [warning + "missing " + ", ".join(missing) + ". Inference is unavailable."]
    endpoint = urllib.parse.urlsplit(url)
    path = endpoint.path.rstrip("/")
    if endpoint.query or not path.endswith("/chat/completions"):
        return [warning + "custom chat endpoint. Verify the dialogue and judge IDs with the provider."]
    models_url = endpoint._replace(path=path.removesuffix("/chat/completions") + "/models").geturl()
    request = urllib.request.Request(models_url, headers={"Accept": "application/json"}, method="GET")
    request.add_unredirected_header("Authorization", "Bearer " + token)
    try:
        with safe_open(request, timeout=8) as response:
            data = response.read(2_000_001)
        if len(data) > 2_000_000:
            return [warning + "catalogue exceeds the metadata size limit. Model IDs are unverified."]
        catalogue = json.loads(data)
    except urllib.error.HTTPError as error:
        status = error.code
        error.close()
        return [warning + f"catalogue returned HTTP {status}. Model IDs and inference are unverified."]
    except (http.client.HTTPException, OSError, ValueError, RecursionError):
        return [warning + "catalogue unavailable or invalid. Model IDs and inference are unverified."]
    if not isinstance(catalogue, dict) or not isinstance(catalogue.get("data"), list):
        return [warning + "invalid catalogue format. Model IDs and inference are unverified."]
    listed = {row["id"] for row in catalogue["data"]
              if isinstance(row, dict) and isinstance(row.get("id"), str)}
    lines = []
    for role, configured in (("dialogue", model), ("judge", judge_model)):
        if configured and configured in listed:
            lines.append(f"provider: {role} model ID listed. Inference untested.")
        elif configured:
            lines.append(warning + f"{role} model ID absent from the returned catalogue. Inference untested.")
        else:
            lines.append(warning + f"{role} model ID is missing.")
    return lines
