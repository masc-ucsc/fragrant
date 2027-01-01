#!/usr/bin/env bash
set -euo pipefail

export LHD_SIMRT="$TEST_SRCDIR/$2"
cd "$TEST_SRCDIR/$TEST_WORKSPACE"
exec make LHD="$TEST_SRCDIR/$1" OUT="$TEST_TMPDIR" "$3"
