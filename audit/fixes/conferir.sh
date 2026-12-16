#!/system/bin/sh
# Compara a instalação atual com as bases de 05/12/2026. Apenas leitura.
dir=$(dirname "$0")
hashes="$dir/apk_sha256.txt"
if [ ! -r "$hashes" ]; then hashes="$dir/../apk_sha256.txt"; fi
if [ ! -r "$hashes" ]; then
    echo "Extraia o pacote inteiro antes de conferir." >&2
    exit 1
fi
while read -r expected path; do
    pkg=${path#APKs/}
    pkg=${pkg%/base.apk}
    case "$pkg" in
        com.glass.ios27tilt|dev.codex.oneuiliquidglass|dev.flexy.fluidmotion|dev.codex.iosnotifications|com.monotonnoe.oneglass) ;;
        *) continue ;;
    esac
    base=$(pm path "$pkg" </dev/null 2>/dev/null | sed -n 's/^package:\(.*\/base\.apk\)$/\1/p' | head -n 1)
    if [ -z "$base" ] || [ ! -r "$base" ]; then
        echo "$pkg  INDISPONÍVEL (ausente ou sem acesso)"
        continue
    fi
    actual=$(sha256sum "$base")
    actual=${actual%% *}
    if [ "$actual" = "$expected" ]; then
        echo "$pkg  MESMA BASE"
    else
        echo "$pkg  DIFERENTE — preserve a versão instalada até conferir a origem"
    fi
done < "$hashes"
