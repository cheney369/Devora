#!/usr/bin/env bash
set -euo pipefail
exec python .devora/scripts/python/workflow.py "$@"
