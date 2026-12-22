#!/usr/bin/env python3
"""Deploy this repository's automations to Home Assistant."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import sys
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit, urlunsplit
from urllib.request import Request, urlopen

try:
    import yaml
    import websocket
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


CATEGORY = "ANENJI"
ICON = "mdi:generator-portable"


class Registry:
    """Home Assistant WebSocket connection for registry metadata."""

    def __init__(self, url, token):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise RuntimeError("HA_URL must be an http or https base URL")
        ws_url = urlunsplit(("wss" if parts.scheme == "https" else "ws",
                            parts.netloc, parts.path.rstrip("/") + "/api/websocket", "", ""))
        self.socket = websocket.create_connection(ws_url, timeout=30)
        self.next_id = 0
        try:
            if json.loads(self.socket.recv()).get("type") != "auth_required":
                raise RuntimeError("Unexpected Home Assistant WebSocket greeting")
            self.socket.send(json.dumps({"type": "auth", "access_token": token}))
            if json.loads(self.socket.recv()).get("type") != "auth_ok":
                raise RuntimeError("Home Assistant WebSocket authentication failed")
        except Exception:
            self.socket.close()
            raise

    def close(self):
        self.socket.close()

    def call(self, command, **fields):
        self.next_id += 1
        self.socket.send(json.dumps({"id": self.next_id, "type": command, **fields}))
        while True:
            response = json.loads(self.socket.recv())
            if response.get("id") != self.next_id:
                continue
            if not response.get("success"):
                raise RuntimeError(f"{command} failed: {response.get('error')}")
            return response.get("result")

    def plan_helpers(self, definitions, states):
        stored = {item["id"]: item for item in self.call("input_number/list")}
        entries = self.call("config/entity_registry/list")
        registry = {entry["entity_id"]: entry for entry in entries}
        live = {state["entity_id"]: state["state"] for state in states}
        plan = []
        for key, config in definitions.items():
            entity_id = f"input_number.{key}"
            if entity_id in live or entity_id in registry:
                entry = registry.get(entity_id)
                unique_id = str(entry["unique_id"]) if entry else key
                if unique_id not in stored or (entry and entry.get("platform") != "input_number"):
                    raise RuntimeError(f"{entity_id} is not an editable storage helper; update it in Home Assistant")
                # Updating bounds can clamp the current value. Refuse if it cannot be preserved.
                try:
                    value = float(live[entity_id])
                    in_range = config["min"] <= value <= config["max"]
                except (KeyError, ValueError, TypeError):
                    in_range = False
                if not in_range:
                    raise RuntimeError(f"Cannot preserve {entity_id} within the configured bounds")
                print(f"Update settings for {entity_id}, preserving its value")
                plan.append(("update", unique_id, config))
            else:
                if key in stored or any(entry.get("platform") == "input_number"
                                        and str(entry["unique_id"]) == key for entry in entries):
                    raise RuntimeError(f"{entity_id} exists under a different entity ID; resolve it in Home Assistant")
                print(f"Create {entity_id} with default {config['initial']}%")
                plan.append(("create", key, config))
        return plan

    def apply_helpers(self, plan):
        for action, key, config in plan:
            if action == "create":
                result = self.call("input_number/create", **config)
                if result["id"] != key:
                    raise RuntimeError(f"Helper {key} was created with unexpected ID {result['id']}; review it in Home Assistant")
                print(f"Created input_number.{key}")
            else:
                settings = {name: value for name, value in config.items() if name != "initial"}
                self.call("input_number/update", input_number_id=key, **settings)
                print(f"Updated settings for helper {key}")

    def ensure_category(self):
        categories = self.call("config/category_registry/list", scope="automation")
        matches = [item for item in categories if item["name"] == CATEGORY]
        if len(matches) > 1:
            raise RuntimeError(f"Multiple automation categories named {CATEGORY}")
        if not matches:
            return self.call("config/category_registry/create", scope="automation",
                             name=CATEGORY, icon=ICON)["category_id"]
        category = matches[0]
        if category.get("icon") != ICON:
            self.call("config/category_registry/update", scope="automation",
                      category_id=category["category_id"], icon=ICON)
        return category["category_id"]

    def apply_metadata(self, automation_ids, category_id):
        deadline = time.monotonic() + 30
        while True:
            entries = self.call("config/entity_registry/list")
            entities = {str(entry["unique_id"]): entry["entity_id"] for entry in entries
                        if entry.get("platform") == "automation"
                        and entry["entity_id"].startswith("automation.")}
            if all(key in entities for key in automation_ids):
                break
            if time.monotonic() >= deadline:
                missing = [key for key in automation_ids if key not in entities]
                raise RuntimeError(f"Automation registry entries not found: {missing}")
            time.sleep(1)
        for key in automation_ids:
            self.call("config/entity_registry/update", entity_id=entities[key],
                      categories={"automation": category_id}, icon=ICON)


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

    with (ROOT / "helpers.yaml").open() as stream:
        helpers = yaml.safe_load(stream)["input_number"]

    with closing(Registry(url, token)) as registry:
        helper_plan = registry.plan_helpers(helpers, states)
        if args.dry_run:
            print("Dry run complete. No changes made.")
            return
        registry.apply_helpers(helper_plan)
        category_id = registry.ensure_category()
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

        registry.apply_metadata([payload["id"] for _, _, _, payload in plan], category_id)
        print(f"Assigned {CATEGORY} and {ICON} to all deployed automations.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError, OSError, yaml.YAMLError, websocket.WebSocketException) as error:
        sys.exit(str(error))
