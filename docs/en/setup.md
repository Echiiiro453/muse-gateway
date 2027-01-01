# Install and verify Muse Gateway

[Documentation](../README.md) · [Português](../pt-BR/setup.md) · [Connect a client](clients.md)

## Before starting

1. Download and extract the [latest source release](https://github.com/Echiiiro453/muse-gateway/releases/latest) or clone the repository. Run commands from its root.
2. Export **only your own Muse session** in Netscape cookies.txt format. Include the relevant `muse.ai` and Hatch cookies. Store the file privately, outside the repository and shared or synced folders. The gateway does not automate login.
3. Choose **one** startup method. The default port is `18081`. Each instance needs its own port, cookie file and writable state directory. Protect logs, state and backups like credentials.

## Windows

Install Python 3.11+ with pip and Tcl/Tk. Double-click `Muse.cmd`, click **Procurar** to select the cookie file, then **Iniciar**. Wait for **Conectado ao Muse** and leave the window open. **Configurar OpenCode** is optional. See the [assistant guide](../muse-facil.md) (PT-BR).

For manual setup in PowerShell, adjust the file path:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe server.py --cookies "$HOME\.config\muse-gateway\cookies-muse.txt"
```

Replace `-3.11` with the installed Python version if necessary. Use `.\.venv\Scripts\python.exe scripts\watchdog.py --verbose` in a second terminal to verify.

## Linux

Run as a regular user from the extracted folder with Bash, GNU coreutils and Python 3.11+ with `venv`. On Debian/Ubuntu, install missing prerequisites with `sudo apt install python3 python3-venv`. Adjust the path to your Netscape cookie file:

```bash
bash install.sh --cookies "$HOME/cookies-muse.txt" --start
```

The installer sets the cookie file mode to `600` and records only its path in `~/.config/muse-gateway/cookies.path`. Keep the file and source directory in place. Omit `--start` to install only. Add `--rtc` for optional voice dependencies. Start again with `~/.local/bin/muse-gateway` and stop with Ctrl+C. The default address is `127.0.0.1:18081`. To change the port, run `PORT=18082 ~/.local/bin/muse-gateway`.

Check readiness from a second terminal using the default settings:

```bash
export MUSE_STATE_DIR="$HOME/.local/state/muse-gateway"
"$HOME/.local/share/muse-gateway/venv/bin/python" scripts/watchdog.py --verbose
```

The key is stored in `~/.local/state/muse-gateway/gateway-api-key.txt`. `MUSE_COOKIES`, `MUSE_STATE_DIR` and `MUSE_API_KEY` override the defaults. To update, stop the process and run `bash install.sh` from the new directory. This reuses `~/.local/share/muse-gateway/venv`, the key and the saved cookie path. To reuse a manual installation's state, set `MUSE_STATE_DIR` to its directory before starting.

## Linux and macOS

Use Python 3.11+ with pip and `venv`. Adjust the cookie path and restrict access to the file before starting:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
chmod 600 "$HOME/.config/muse-gateway/cookies-muse.txt"
.venv/bin/python server.py --cookies "$HOME/.config/muse-gateway/cookies-muse.txt"
```

In a second terminal at the project root, run `.venv/bin/python scripts/watchdog.py --verbose`. Expect `[watchdog] ok`. Stop the server with Ctrl+C after active tasks finish.

## Docker Compose

The supplied [Compose file](../../docker-compose.yml) builds from source with Compose v2. On a POSIX host:

```bash
export MUSE_COOKIES="$HOME/.config/muse-gateway/cookies-muse.txt"
test -f "$MUSE_COOKIES" && docker compose up -d --build
docker compose ps
```

The host publishes only `127.0.0.1:18081`. The container runs as UID `10001`; grant that user read access to the cookie file without making it public. The mount is read-only. If cookies expire, replace the host file and recreate the container with `docker compose up -d --force-recreate`. The `gateway-state` volume survives `docker compose down`; `down -v` deletes it.

To use the generated key from a local Bash client, capture it without printing it. Disable shell tracing first.

```bash
export MUSE_API_KEY="$(docker compose exec -T gateway cat /app/state/gateway-api-key.txt)"
```

The container health check tests HTTP availability. Check `/readyz` from the host to confirm the backend is usable. The stock image omits the optional WebRTC dependencies.

## Verify access

For a source install the generated key defaults to `gateway-api-key.txt` in the project root. `MUSE_STATE_DIR` changes that directory; `MUSE_API_KEY` overrides the file. Only a newly generated key may appear in an interactive terminal. Keep screen recordings and shell tracing off.

In a local Bash shell with Python, run the following using the generated key or the environment variable from Docker. The first command reads a local file only if needed.

```bash
export MUSE_API_KEY="${MUSE_API_KEY:-$(cat "${MUSE_STATE_DIR:-.}/gateway-api-key.txt")}"
python3 - <<'PY'
import json, os, urllib.request
request = urllib.request.Request("http://127.0.0.1:18081/readyz",
    headers={"Authorization": "Bearer " + os.environ["MUSE_API_KEY"]})
local = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with local.open(request, timeout=20) as response:
    state = json.load(response)
    print(response.status, state["status"], state["version"])
PY
```

Expect `200 ready` and a version number. [Connect your client](clients.md) from this shell. Run `unset MUSE_API_KEY` afterwards. A ready backend can still fail a generation or tool call.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Connection refused | Start `server.py` or the assistant. Check the port and avoid running two instances. Direct `uvicorn server:app` skips required initialization. |
| `401` or `403` | Read the key for the active instance and use `127.0.0.1`. Check the Host header. Never paste a cookie into the API key field. |
| `429` or `503 busy` | Check concurrency and wait for a slot. Respect `Retry-After` when present. |
| `503 unavailable` | Verify cookie format, access permissions, session validity and connectivity to Muse. |
| Missing attachment | Check that the client sends the format on the selected route. See [media limits](media.md). |

For more detail, see [configuration](configuration.md), [operations](operations.md) and [security](../../SECURITY.md).
