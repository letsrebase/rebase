"""The I/O: GitHub as the App, Entra's keys, the one machine, and the controller's few blobs."""

import functools
import json
import time
import urllib.error
import urllib.request
from datetime import datetime

import jwt
from azure.identity import ManagedIdentityCredential

GITHUB = "https://api.github.com"
MANAGEMENT = "https://management.azure.com"
COMPUTE_API = "2024-07-01"


def timestamp(text: str | None) -> float:
    return datetime.fromisoformat(text).timestamp() if text else 0.0


@functools.cache
def signing_keys(tenant_id: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"https://login.microsoftonline.com/{tenant_id}/discovery/keys")


def verified_claims(token: str, tenant_id: str) -> dict:
    """Claims of a token the tenant signed and that has not expired; raises jwt.PyJWTError.

    Who it is for and from is logic.is_machine_token's business.
    """
    key = signing_keys(tenant_id).get_signing_key_from_jwt(token)
    return jwt.decode(token, key.key, algorithms=["RS256"], options={"verify_aud": False})


def call(
    method: str, url: str, token: str, data: bytes | None = None, headers: dict | None = None
) -> bytes:
    request = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    request.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read()


class GitHub:
    def __init__(self, app_id: str, private_key: str) -> None:
        self._app_id = app_id
        self._private_key = private_key
        self._tokens: dict[str, str] = {}

    def _call(self, method: str, path: str, token: str, payload: dict | None = None) -> dict:
        data = None if payload is None else json.dumps(payload).encode()
        headers = {"Accept": "application/vnd.github+json"}
        body = call(method, GITHUB + path, token, data, headers)
        return json.loads(body) if body else {}

    def _token(self, scope: str) -> str:
        if scope not in self._tokens:
            now = int(time.time())
            app = jwt.encode(
                {"iat": now - 60, "exp": now + 540, "iss": self._app_id},
                self._private_key,
                algorithm="RS256",
            )
            installation = self._call("GET", f"/{scope}/installation", app)["id"]
            access = self._call("POST", f"/app/installations/{installation}/access_tokens", app)
            self._tokens[scope] = access["token"]
        return self._tokens[scope]

    def request(
        self, scope: str, path: str = "", method: str = "GET", payload: dict | None = None
    ) -> dict:
        """A call under `scope`, "repos/<owner>/<repo>" or "orgs/<org>", as the installation."""
        return self._call(method, f"/{scope}{path}", self._token(scope), payload)


class Azure:
    def __init__(self, vm_id: str, state_url: str) -> None:
        self._vm = MANAGEMENT + vm_id
        self._state = state_url.rstrip("/")
        self._credential = ManagedIdentityCredential()

    def _token(self, resource: str) -> str:
        return self._credential.get_token(f"{resource}/.default").token

    def vm(self) -> tuple[str, float]:
        """Power state ("running", "deallocated", ...) and creation time."""
        url = f"{self._vm}?$expand=instanceView&api-version={COMPUTE_API}"
        properties = json.loads(call("GET", url, self._token(MANAGEMENT)))["properties"]
        power = next(
            (
                status["code"].removeprefix("PowerState/")
                for status in properties["instanceView"]["statuses"]
                if status["code"].startswith("PowerState/")
            ),
            "unknown",
        )
        return power, timestamp(properties.get("timeCreated"))

    def start(self) -> None:
        call("POST", f"{self._vm}/start?api-version={COMPUTE_API}", self._token(MANAGEMENT), b"")

    def deallocate(self) -> None:
        call(
            "POST", f"{self._vm}/deallocate?api-version={COMPUTE_API}", self._token(MANAGEMENT), b""
        )

    def read(self, name: str):
        """The JSON value of a state blob, None before its first write."""
        headers = {"x-ms-version": "2023-11-03"}
        try:
            body = call(
                "GET",
                f"{self._state}/{name}",
                self._token("https://storage.azure.com"),
                headers=headers,
            )
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            raise
        return json.loads(body)

    def write(self, name: str, value) -> None:
        headers = {"x-ms-version": "2023-11-03", "x-ms-blob-type": "BlockBlob"}
        token = self._token("https://storage.azure.com")
        call("PUT", f"{self._state}/{name}", token, json.dumps(value).encode(), headers)
