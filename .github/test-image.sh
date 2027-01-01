#!/usr/bin/env bash
# Tests a container image: runs the tests inside it, then starts it as an MCP client would.
# Usage: test-image.sh IMAGE PLATFORM SOURCE_FOLDER
set -euo pipefail
image=$1 platform=$2 source=$(cd "$3" && pwd)

for test in "$source"/tests/test_*.py; do
  docker run --rm --platform "$platform" -v "$source/tests:/app/tests:ro" \
    --entrypoint python "$image" "tests/$(basename "$test")"
done

tools=$({
  echo '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"ci","version":"1"}}}'
  echo '{"jsonrpc":"2.0","method":"notifications/initialized"}'
  echo '{"jsonrpc":"2.0","id":2,"method":"tools/list"}'
  sleep 20
} | docker run --rm -i --platform "$platform" "$image" |
  jq -s 'map(select(.id == 2))[0].result.tools | length')
expected=$(grep -c '^@mcp.tool' "$source/ruckus_one.py")
echo "$platform: $tools of $expected tools listed"
[ "$tools" -eq "$expected" ]
