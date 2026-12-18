"""Deployment-only update protocol contract. Draft; not mounted as a production API."""
import json
import re
from pathlib import Path
from dataclasses import dataclass, asdict

VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?\Z")

@dataclass(frozen=True)
class Package:
    kind: str
    version: str
    digest: str


class Contract:
    """State machine for the control plane. The browser receives action results, not commands."""

    def __init__(self):
        self.current = Package("", "5.0.1", "")
        self.active_job = None
        self.last_error = None
        self.generation = 0

    def prepare(self, version, digest):
        if self.active_job or not self.current.version or not VERSION.fullmatch(version):
            return False
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            return False
        self.active_job = {"target": version, "digest": digest, "state": "staging", "id": self.generation + 1}
        return True

    def fail(self, reason):
        if self.active_job:
            self.active_job["state"] = "failed"
            self.last_error = reason
        return reason

    def published(self, package):
        self.current = package
        self.generation += 1
        if self.active_job and self.active_job["target"] == package.version and self.active_job["digest"] == package.digest:
            self.active_job["state"] = "verified"
        return True

    def rollback(self):
        return {"requires_stop": bool(self.active_job), "data_kept": True}

    def summary(self):
        return {"current": self.current.version, "active": self.active_job, "lastError": self.last_error}
