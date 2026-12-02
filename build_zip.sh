#!/bin/sh
# Собирает dist/kk_finds-<версия>.zip для «Модули → Установить из ZIP».
set -e
cd "$(dirname "$0")"
VERSION=$(sed -n 's/^version=//p' kk_finds/metadata.txt)
mkdir -p dist
ZIP="dist/kk_finds-$VERSION.zip"
rm -f "$ZIP"
zip -qr "$ZIP" kk_finds -x '*__pycache__*' '*.pyc' '*.DS_Store'
echo "$ZIP"
