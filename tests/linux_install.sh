#!/usr/bin/env bash
# Offline smoke test. The fake interpreter records arguments, never opens a socket.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
export HOME="$tmp/user home" PYTHON="$tmp/python" PORT=18222
unset MUSE_COOKIES MUSE_STATE_DIR MUSE_API_KEY
mkdir -p "$HOME" "$tmp/source tree/muse"
cp "$root/install.sh" "$root/requirements.txt" "$root/requirements-rtc.txt" "$tmp/source tree/"
cd "$tmp/source tree"
touch server.py muse/__init__.py
cat > "$PYTHON" <<'STUB'
#!/usr/bin/env bash
set -eu
if [[ $* == '-I -m venv '* ]]; then
    mkdir -p "$4/bin"
    cp "$0" "$4/bin/python"
    chmod +x "$4/bin/python"
elif [[ $1 == -m ]]; then
    printf '%s\n' "$@" >> "$HOME/deps"
elif [[ $1 == -B ]]; then
    [[ $PWD == */'source tree' && $MUSE_STATE_DIR == "$HOME/.local/state/muse-gateway" ]]
    [[ $3 == server.py && $4 == --cookies && $5 == "$HOME/session test.txt" ]]
    [[ $6 == --host && $7 == 127.0.0.1 && $8 == --port && $9 == 18222 ]]
    touch "$HOME/started"
fi
STUB
chmod +x "$PYTHON"
if [[ $OSTYPE == msys* || $OSTYPE == cygwin* ]]; then
    # Windows ACLs do not expose chmod 600 through Git Bash.
    printf '#!/bin/sh\necho 600\n' > "$tmp/stat"
    chmod +x "$tmp/stat"
    export PATH="$tmp:$PATH"
fi
bash -n install.sh
bash install.sh --help >/dev/null
if bash install.sh --cookies missing 2>/dev/null; then exit 1; fi
if bash install.sh --unknown 2>/dev/null; then exit 1; fi
printf 'fake-cookie\n' > "$HOME/session test.txt"
bash install.sh --cookies "$HOME/session test.txt" --rtc --start
test -f "$HOME/started"
grep -q 'requirements-rtc.txt' "$HOME/deps"
if [[ $OSTYPE == linux* ]]; then
    [[ $(stat -c %a "$HOME/session test.txt") == 600 ]]
    [[ $(stat -c %a "$HOME/.local/state/muse-gateway") == 700 ]]
fi
key=$HOME/.local/state/muse-gateway/gateway-api-key.txt
printf 'test-only\n' > "$key"
rm "$HOME/started"
bash install.sh
test ! -f "$HOME/started"
grep -Fxq test-only "$key"
"$HOME/.local/bin/muse-gateway"
test -f "$HOME/started"
rm "$HOME/session test.txt"
if "$HOME/.local/bin/muse-gateway" 2>/dev/null; then exit 1; fi
printf 'unrelated\n' > "$HOME/.local/bin/muse-gateway"
if bash install.sh 2>/dev/null; then exit 1; fi
grep -Fxq unrelated "$HOME/.local/bin/muse-gateway"
echo 'Linux installer smoke OK'
