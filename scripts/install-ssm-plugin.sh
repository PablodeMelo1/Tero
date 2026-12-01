#!/usr/bin/env bash
set -Eeuo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
version=1.2.896.0
fingerprint=7959637124CE093AD501D47A2C4D4AFF6F6757EE
installer_dir=$(mktemp -d)
trap 'rm -rf -- "$installer_dir"' EXIT
base="https://s3.amazonaws.com/session-manager-downloads/plugin/$version/ubuntu_64bit"
curl --fail --silent --show-error --proto '=https' --proto-redir '=https' --location --retry 3 \
  "$base/session-manager-plugin.deb" -o "$installer_dir/plugin.deb"
curl --fail --silent --show-error --proto '=https' --proto-redir '=https' --location --retry 3 \
  "$base/session-manager-plugin.deb.sig" -o "$installer_dir/plugin.deb.sig"
mkdir -m 700 "$installer_dir/keyring"
gpg --batch --homedir "$installer_dir/keyring" --import "$root/.ci/session-manager-plugin.asc"
actual_fingerprint=$(gpg --batch --homedir "$installer_dir/keyring" --with-colons \
  --fingerprint "$fingerprint" | awk -F: '$1 == "fpr" {print $10; exit}')
[[ "$actual_fingerprint" == "$fingerprint" ]]
gpg --batch --homedir "$installer_dir/keyring" \
  --verify "$installer_dir/plugin.deb.sig" "$installer_dir/plugin.deb"
sudo dpkg -i "$installer_dir/plugin.deb"
[[ "$(session-manager-plugin --version)" == "$version" ]]
