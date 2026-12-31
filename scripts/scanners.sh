#!/usr/bin/env bash
# The two scanners of "make test-security", each pinned by its digest. The digests are the
# multi-platform indexes. "make setup" runs this file to download them, and the scripts that
# use them read it.
# shellcheck disable=SC2034
GITLEAKS=ghcr.io/gitleaks/gitleaks:v8.30.1@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f
GRYPE=ghcr.io/anchore/grype:v0.124.0@sha256:4a04a5aa499cf7b31034a7a64adc098d642ab35b76535db878503dfacf8e9a77

if [ "${BASH_SOURCE[0]}" = "$0" ]; then
  set -euo pipefail
  docker pull --quiet "$GITLEAKS"
  docker pull --quiet "$GRYPE"
fi
