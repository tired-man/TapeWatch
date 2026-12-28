from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

import httpx

logger = logging.getLogger(__name__)

METADATA_TOKEN_URL = (
    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
)


class FirestoreKVClient:
    """
    Lightweight zero-extra-dependency Firestore REST client for Cloud Run.
    Authenticates automatically via the GCE Metadata Server service account token
    and stores JSON documents in `projects/{project}/databases/{database}/documents/tapewatch_state/{key}`.
    """

    def __init__(self, project_id: str, database_id: str = "tapewatch-db") -> None:
        self.project_id = project_id
        self.database_id = database_id
        self._base_url = (
            f"https://firestore.googleapis.com/v1/projects/{project_id}"
            f"/databases/{database_id}/documents/tapewatch_state"
        )
        self._token: str = ""
        self._token_exp: float = 0.0
        self._client = httpx.Client(timeout=6.0)

    def _get_token(self) -> str:
        now = time.time()
        if self._token and now < self._token_exp - 60:
            return self._token
        r = self._client.get(METADATA_TOKEN_URL, headers={"Metadata-Flavor": "Google"})
        r.raise_for_status()
        data = r.json()
        self._token = data["access_token"]
        self._token_exp = now + float(data.get("expires_in", 3600))
        return self._token

    def get_json(self, key: str) -> Any | None:
        try:
            token = self._get_token()
            r = self._client.get(
                f"{self._base_url}/{key}",
                headers={"Authorization": f"Bearer {token}"},
            )
            if r.status_code == 404:
                return None
            r.raise_for_status()
            raw = r.json().get("fields", {}).get("json", {}).get("stringValue")
            return json.loads(raw) if raw else None
        except Exception as exc:
            logger.warning("Firestore GET %s failed: %s", key, exc)
            return None

    def set_json(self, key: str, value: Any) -> bool:
        try:
            token = self._get_token()
            body = {
                "fields": {
                    "json": {"stringValue": json.dumps(value, ensure_ascii=False)},
                    "updatedAt": {"doubleValue": time.time()},
                }
            }
            r = self._client.patch(
                f"{self._base_url}/{key}",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json=body,
            )
            r.raise_for_status()
            return True
        except Exception as exc:
            logger.warning("Firestore PATCH %s failed: %s", key, exc)
            return False


def create_firestore_kv_from_env() -> FirestoreKVClient | None:
    project_id = os.environ.get("FIRESTORE_PROJECT_ID", "").strip()
    database_id = os.environ.get("FIRESTORE_DATABASE_ID", "tapewatch-db").strip()
    if not project_id:
        return None
    return FirestoreKVClient(project_id=project_id, database_id=database_id)
