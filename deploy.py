#!/usr/bin/env python3
"""Deploy this repository's automations to Home Assistant."""
import argparse
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

try:
    import yaml
    from dotenv import dotenv_values
except ImportError:
    sys.exit("Install dependencies first: python3 -m pip install -r requirements.txt")

ROOT = Path(__file__).resolve().parent
FILES = (
    "limit-soc.yaml",
    "low-soc.yaml",
    "minimum-soc.yaml",
    "overnight-charge-start.yaml",
    "overnight-charge-end.yaml",
    "solar-notification.yaml",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="Inspect remote configuration without writing")
    args = parser.parse_args()
    settings = dotenv_values(ROOT / ".env", interpolate=False)
    url = settings.get("HA_URL")
    if not url:
        parser.error("Set HA_URL in the project .env file (see .env.example)")
    token = settings.get("HA_TOKEN")
    if not token:
        parser.error("Set HA_TOKEN in the project .env file (see .env.example)")

    def request(method, path, payload=None, missing_ok=False):
        data = None if payload is None else json.dumps(payload).encode()
        req = Request(url.rstrip("/") + "/api/" + path, data=data, method=method,
                      headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=30) as response:
                body = response.read()
                return json.loads(body) if body else None
        except HTTPError as exc:
            if missing_ok and exc.code == 404:
                return None
            raise RuntimeError(f"{method} {path}: HTTP {exc.code} {exc.read().decode(errors='replace')}") from exc
        except URLError as exc:
            raise RuntimeError(f"Cannot reach Home Assistant: {exc.reason}") from exc

    configs = []
    for filename in FILES:
        with (ROOT / "src" / filename).open() as stream:
            config = yaml.safe_load(stream)
        if not isinstance(config, dict) or not isinstance(config.get("alias"), str):
            raise RuntimeError(f"Invalid automation in {filename}")
        configs.append((filename, config))

    states = request("GET", "states")
    remote = {}
    unidentified = set()
    for state in states:
        if not state["entity_id"].startswith("automation."):
            continue
        attributes = state.get("attributes", {})
        key = attributes.get("id")
        if key is None:
            unidentified.add(attributes.get("friendly_name"))
            continue
        key = str(key)
        existing = request("GET", "config/automation/config/" + quote(key, safe=""), missing_ok=True)
        if existing is not None:
            remote[key] = existing
        else:
            unidentified.add(attributes.get("friendly_name"))

    plan = []
    for filename, config in configs:
        alias = config["alias"]
        if alias in unidentified:
            raise RuntimeError(f"{alias}: existing automation has no editable config ID; resolve it in Home Assistant first")
        matches = [key for key, value in remote.items() if value.get("alias") == alias]
        if len(matches) > 1:
            raise RuntimeError(f"Multiple automations have alias {alias!r}; refusing ambiguous replacement")
        key = matches[0] if matches else "anenji_" + Path(filename).stem.replace("-", "_")
        path = "config/automation/config/" + quote(key, safe="")
        existing = request("GET", path, missing_ok=True)
        if existing is not None and existing.get("alias") != alias:
            raise RuntimeError(f"ID {key} belongs to another automation")
        payload = dict(config, id=key)
        plan.append((filename, path, existing, payload))
        print(f"{'Replace' if existing is not None else 'Create'} {filename} (ID {key})")

    if args.dry_run:
        print("Dry run complete. No changes made.")
        return

    backup_dir = ROOT / ".deploy-backups"
    backup_dir.mkdir(mode=0o700, exist_ok=True)
    backup = backup_dir / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + ".json")
    fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump({path: existing for _, path, existing, _ in plan}, stream, indent=2)
    print(f"Backup saved to {backup}")

    for filename, path, existing, payload in plan:
        # The editor API merges top-level fields on POST. Remove the old entry
        # first so obsolete fields cannot survive a replacement.
        if existing is not None:
            request("DELETE", path)
        try:
            request("POST", path, payload)
        except Exception:
            if existing is not None:
                try:
                    request("POST", path, existing)
                    print(f"Restored {filename} after failed deployment", file=sys.stderr)
                except Exception as restore_error:
                    print(f"Restore failed for {filename}: {restore_error}. Use {backup}", file=sys.stderr)
            raise
        print(f"Deployed {filename}")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError, yaml.YAMLError) as error:
        sys.exit(str(error))
