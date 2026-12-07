#!/data/data/com.termux/files/usr/bin/bash
# Separa os assets do release BYI4-OTA em releases próprios:
#   super      -> super.img.zip.001-006
#   deathui-v7 -> DeathUI-V7.zip.001-004
#   logs       -> deathui9-test.zip
#   BYI4-OTA   -> fica só com vendor.img, vndk apex e o .bin
# Cada arquivo é baixado, reenviado, conferido pelo SHA-256 que o GitHub
# calcula, e só então removido do BYI4-OTA. Pode rodar de novo se parar
# no meio: arquivos já movidos são pulados.
#
# Termux:
#   pkg install gh jq coreutils
#   gh auth login
#   bash organize-releases.sh
# Precisa de ~2 GB livres no armazenamento interno (um arquivo por vez).
# Use Wi-Fi e deixe o carregador ligado: são ~21 GB de download e upload.
set -euo pipefail

REPO=DeathThoughts/deathui-v7-audit
SRC=BYI4-OTA

for cmd in gh jq sha256sum; do
  command -v "$cmd" >/dev/null || { echo "Falta '$cmd'. Rode: pkg install gh jq coreutils"; exit 1; }
done
gh auth status >/dev/null 2>&1 || { echo "Faça login antes: gh auth login"; exit 1; }

# Pasta temporária dentro do Termux (não no /sdcard, que é mais lento).
WORK=$(mktemp -d "${TMPDIR:-$HOME}/organize-releases.XXXXXX")

# Impede o Android de suspender o Termux durante as transferências.
if command -v termux-wake-lock >/dev/null; then termux-wake-lock; fi
cleanup() {
  rm -rf "$WORK"
  if command -v termux-wake-unlock >/dev/null; then termux-wake-unlock; fi
}
trap cleanup EXIT

retry() { # tenta até 5 vezes; rede móvel cai
  local n
  for n in 1 2 3 4 5; do
    "$@" && return 0
    echo "   falhou (tentativa $n/5), esperando $((n * 10))s..." >&2
    sleep $((n * 10))
  done
  return 1
}

ensure_release() { # tag title notes
  gh release view "$1" -R "$REPO" >/dev/null 2>&1 ||
    retry gh release create "$1" -R "$REPO" --target main --title "$2" --notes "$3"
}

digest() { # tag name -> sha256:...
  gh api "repos/$REPO/releases/tags/$1" \
    --jq ".assets[] | select(.name==\"$2\") | .digest"
}

move() { # name dest_tag
  local name=$1 dst=$2 src_digest dst_digest local_digest
  src_digest=$(retry digest "$SRC" "$name")
  if [ -z "$src_digest" ]; then
    echo "-- $name não está mais em $SRC, pulando"; return
  fi
  dst_digest=$(retry digest "$dst" "$name")
  if [ "$dst_digest" != "$src_digest" ]; then
    echo ">> baixando $name"
    retry gh release download "$SRC" -R "$REPO" -p "$name" -D "$WORK" --clobber
    local_digest="sha256:$(sha256sum "$WORK/$name" | cut -d' ' -f1)"
    [ "$local_digest" = "$src_digest" ] || { echo "!! download corrompido: $name"; exit 1; }
    echo ">> enviando $name para $dst"
    # --clobber substitui um envio anterior que tenha ficado pela metade.
    retry gh release upload "$dst" -R "$REPO" "$WORK/$name" --clobber
    rm -f "$WORK/$name"
    dst_digest=$(retry digest "$dst" "$name")
  fi
  if [ "$dst_digest" = "$src_digest" ]; then
    echo ">> conferido ($src_digest), removendo $name de $SRC"
    retry gh release delete-asset "$SRC" "$name" -R "$REPO" -y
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

retry gh release edit "$SRC" -R "$REPO" --title "BYI4 OTA" \
  --notes "Componentes BYI4: vendor.img, com.android.vndk.v34.apex e o pacote OTA (.bin)."

echo "Pronto."
gh release list -R "$REPO"
