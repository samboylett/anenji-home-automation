# Deploying automations

Install Python 3 and create a long-lived access token in your Home Assistant profile.

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install -r requirements.txt
cp .env.example .env
chmod 600 .env
# Edit .env and set HA_URL and HA_TOKEN.
./deploy.py --dry-run
./deploy.py
```

The script requires `HA_URL` and `HA_TOKEN` in the project’s `.env` file. Set `HA_URL` to your Home Assistant base URL, such as `http://192.168.55.123:8123`. The file is ignored by Git.

The script reads `helpers.yaml`, creates missing number helpers with their documented defaults, and updates existing helper settings, including icons. Existing values are preserved. Deployment stops if a value cannot be preserved within the configured bounds or a helper is not editable through the helper API. Manage their values under Devices & Services → Helpers in Home Assistant. Dry runs report which helpers would be created or updated.

The script matches existing automations by exact alias and retains their IDs. New automations use stable IDs derived from filenames. Duplicate aliases and conflicting IDs stop deployment. Automations without an editable ID must be managed separately in Home Assistant.

Deployment creates or updates the `ANENJI` automation category with icon `mdi:generator-portable`, then assigns that category and icon to each deployed automation. This metadata is stored in Home Assistant’s registries. Dry runs do not modify it.

Before writing, the script saves the previous configurations in `.deploy-backups/`. Replacement deletes and recreates the editor entry with the same ID, so there is a brief interruption. If creation fails, the script attempts to restore that entry. Earlier successful deployments remain in place. The backup contains the original configurations for manual recovery.

The Home Assistant editor configuration API must be available and the token must belong to an administrator. Prefer HTTPS when available. Do not commit the token or backups.
