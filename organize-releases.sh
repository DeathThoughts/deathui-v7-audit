#!/usr/bin/env bash
# Separa os assets do release BYI4-OTA em releases próprios:
#   super      -> super.img.zip.001-006
#   deathui-v7 -> DeathUI-V7.zip.001-004
#   logs       -> deathui9-test.zip
#   BYI4-OTA   -> fica só com vendor.img, vndk apex e o .bin
# Cada arquivo é baixado, reenviado, conferido pelo SHA-256 que o GitHub
# calcula, e só então removido do BYI4-OTA. Pode rodar de novo se parar
# no meio: arquivos já movidos são pulados.
# Requer: gh (logado), jq, sha256sum. Precisa de ~2 GB livres por vez.
set -euo pipefail

REPO=DeathThoughts/deathui-v7-audit
SRC=BYI4-OTA
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

ensure_release() { # tag title notes
  gh release view "$1" -R "$REPO" >/dev/null 2>&1 ||
    gh release create "$1" -R "$REPO" --target main --title "$2" --notes "$3"
}

digest() { # tag name -> sha256:...
  gh api "repos/$REPO/releases/tags/$1" \
    --jq ".assets[] | select(.name==\"$2\") | .digest"
}

move() { # name dest_tag
  local name=$1 dst=$2 src_digest dst_digest local_digest
  src_digest=$(digest "$SRC" "$name")
  if [ -z "$src_digest" ]; then
    echo "-- $name não está mais em $SRC, pulando"; return
  fi
  dst_digest=$(digest "$dst" "$name")
  if [ -z "$dst_digest" ]; then
    echo ">> baixando $name"
    gh release download "$SRC" -R "$REPO" -p "$name" -D "$WORK" --clobber
    local_digest="sha256:$(sha256sum "$WORK/$name" | cut -d' ' -f1)"
    [ "$local_digest" = "$src_digest" ] || { echo "!! download corrompido: $name"; exit 1; }
    echo ">> enviando $name para $dst"
    gh release upload "$dst" -R "$REPO" "$WORK/$name"
    rm -f "$WORK/$name"
    dst_digest=$(digest "$dst" "$name")
  fi
  if [ "$dst_digest" = "$src_digest" ]; then
    echo ">> conferido ($src_digest), removendo $name de $SRC"
    gh release delete-asset "$SRC" "$name" -R "$REPO" -y
  else
    echo "!! SHA-256 diferente para $name em $dst; nada foi apagado"; exit 1
  fi
}

ensure_release super "DeathUI V7 — super.img" \
  "super.img em seis partes (super.img.zip.001–006). Junte as partes antes de extrair."
ensure_release deathui-v7 "DeathUI 8 Elite V7" \
  "Pacote original da V7 em quatro partes (DeathUI-V7.zip.001–004)."
ensure_release logs "Logs de teste" \
  "Logs capturados no aparelho para depuração."

for i in 001 002 003 004 005 006; do move "super.img.zip.$i" super; done
for i in 001 002 003 004; do move "DeathUI-V7.zip.$i" deathui-v7; done
move deathui9-test.zip logs

gh release edit "$SRC" -R "$REPO" --title "BYI4 OTA" \
  --notes "Componentes BYI4: vendor.img, com.android.vndk.v34.apex e o pacote OTA (.bin)."

echo "Pronto."
gh release list -R "$REPO"
