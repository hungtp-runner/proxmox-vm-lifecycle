"""Small HTTPS API adapter. Credentials and server error bodies never enter output."""

import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request


class LifecycleError(ValueError):
    """An operation failed validation or a service failed to respond safely."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise LifecycleError("API redirects are not permitted")


class Client:
    def __init__(self, url, token_id, secret, ca_file=None):
        parts = urllib.parse.urlsplit(url)
        if (parts.scheme != "https" or not parts.hostname or parts.username
                or parts.password or parts.query or parts.fragment
                or parts.path not in ("", "/")):
            raise LifecycleError("PROXMOX_URL must be an HTTPS origin")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+@[A-Za-z0-9_.-]+![A-Za-z0-9_.-]+", token_id):
            raise LifecycleError("Invalid API token identity")
        if not secret or any(c.isspace() for c in secret):
            raise LifecycleError("Missing or invalid API token secret")
        self.base = url.rstrip("/") + "/api2/json"
        self.authorization = "PVEAPIToken=" + token_id + "=" + secret
        self.opener = urllib.request.build_opener(
            NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=ca_file))
        )

    @classmethod
    def from_environment(cls):
        return cls(os.environ.get("PROXMOX_URL", ""), os.environ.get("PROXMOX_TOKEN_ID", ""),
                   os.environ.get("PROXMOX_TOKEN_SECRET", ""), os.environ.get("PROXMOX_CA_FILE") or None)

    def request(self, method, path, params=None):
        if not path.startswith("/") or "?" in path or "#" in path:
            raise LifecycleError("Invalid API path")
        encoded = urllib.parse.urlencode(params or {})
        url = self.base + path
        body = None
        if method == "GET":
            if encoded:
                url += "?" + encoded
        elif encoded:
            body = encoded.encode("utf-8")
        request = urllib.request.Request(url, data=body, method=method, headers={
            "Authorization": self.authorization,
            "Content-Type": "application/x-www-form-urlencoded",
        })
        try:
            with self.opener.open(request, timeout=30) as response:
                payload = json.load(response)
        except urllib.error.HTTPError as error:
            raise LifecycleError("Proxmox API returned HTTP " + str(error.code)) from None
        except (OSError, ValueError):
            raise LifecycleError("Proxmox API connection or response failed") from None
        if not isinstance(payload, dict) or "data" not in payload:
            raise LifecycleError("Invalid Proxmox API envelope")
        return payload["data"]

    def wait_task(self, node, task, timeout=300):
        if not isinstance(task, str) or not task.startswith("UPID:"):
            raise LifecycleError("Missing task ID; inspect the lab before retrying")
        deadline = time.monotonic() + timeout
        path = "/nodes/" + node + "/tasks/" + urllib.parse.quote(task, safe="") + "/status"
        while time.monotonic() < deadline:
            status = self.request("GET", path)
            if not isinstance(status, dict):
                raise LifecycleError("Invalid task status")
            if status.get("status") == "stopped":
                if status.get("exitstatus") != "OK":
                    raise LifecycleError("Proxmox task failed; inspect task logs in the lab")
                return
            if status.get("status") != "running":
                raise LifecycleError("Unknown task state")
            time.sleep(2)
        raise LifecycleError("Task timed out; remote work may still be running")
