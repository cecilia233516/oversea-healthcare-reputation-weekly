#!/usr/bin/env bash
# 固定发行版；只信任 checksums.txt 中与目标文件完全匹配的 SHA-256。
set -euo pipefail

VERSION="v1.30.1"
VERSION_NUMBER="${VERSION#v}"
REPO="gosom/google-maps-scraper"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
INSTALL_DIR="${INSTALL_DIR:-${ROOT}/.tools}"
ASSET="google_maps_scraper-${VERSION_NUMBER}-linux-amd64"
BASE_URL="https://github.com/${REPO}/releases/download/${VERSION}"
TARGET="${INSTALL_DIR}/google-maps-scraper"
TMP="$(mktemp -d)"
trap 'rm -rf "${TMP}"' EXIT

command -v curl >/dev/null
command -v sha256sum >/dev/null
mkdir -p "${INSTALL_DIR}"

echo "Downloading ${REPO} ${VERSION}"
curl --fail --location --retry 3 --retry-delay 2 \
  "${BASE_URL}/checksums.txt" -o "${TMP}/checksums.txt"
curl --fail --location --retry 3 --retry-delay 2 \
  "${BASE_URL}/${ASSET}" -o "${TMP}/${ASSET}"

EXPECTED="$(awk -v name="${ASSET}" '$2 == name {print $1}' "${TMP}/checksums.txt")"
if [[ -z "${EXPECTED}" || "$(printf '%s\n' "${EXPECTED}" | wc -l)" -ne 1 ]]; then
  echo "发布方 checksums.txt 中没有唯一匹配 ${ASSET} 的校验值" >&2
  exit 1
fi
printf '%s  %s\n' "${EXPECTED}" "${TMP}/${ASSET}" | sha256sum --strict --check -
install -m 0755 "${TMP}/${ASSET}" "${TARGET}"

# 安装采集器自带的 Playwright/Chromium 运行时；不安装 Node 或付费 SDK。
PLAYWRIGHT_INSTALL_ONLY=1 "${TARGET}"
echo "SCRAPER_BIN=${TARGET}"
