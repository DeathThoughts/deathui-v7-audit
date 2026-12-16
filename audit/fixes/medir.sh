#!/system/bin/sh
# Captura só contadores de memória. Não encerra processos, altera configurações ou força GC.
# Uso no Termux após extrair o pacote para Download:
# su -c 'sh /sdcard/Download/medir.sh' > /sdcard/Download/antes.csv
# Após o teste, repita com depois.csv.

parse_memory() {
    mpid=NA pss=NA swap=NA gfx=NA egl=NA views=NA bm=NA size=NA
    while read -r a b c d e f g h i rest; do
        case "$a $b" in
            "** MEMINFO") mpid="$e" ;;
            "TOTAL PSS:") pss="$c"; swap="$rest" ;;
            "EGL mtrack") egl="$c" ;;
            "Bitmap (nonmalloced):") bm="$c"; size="$d" ;;
            "Views: "*) views="$b" ;;
            "Graphics: "*) gfx="$b" ;;
        esac
    done
    if [ "$mpid" != "$3" ] || [ "$pss" = NA ]; then
        echo "Amostra inválida para $2 (PID mudou ou dumpsys sem acesso)." >&2
        return 1
    fi
    printf '%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n' "$1" "$2" "$mpid" "$pss" "$swap" "$gfx" "$egl" "$views" "$bm" "$size"
}

sample() {
    pid=$(pidof "$2" 2>/dev/null)
    pid=${pid%% *}
    if [ -z "$pid" ]; then echo "Processo ausente: $2" >&2; return 1; fi
    if [ -n "$3" ] && [ "$pid" != "$3" ]; then
        echo "PID de $2 mudou. Repita a rodada para comparar o mesmo processo." >&2
        return 1
    fi
    dumpsys meminfo "$pid" | parse_memory "$1" "$2" "$pid"
}

home=com.sec.android.app.launcher
ui=com.android.systemui
homepid=$(pidof "$home" 2>/dev/null)
uipid=$(pidof "$ui" 2>/dev/null)
homepid=${homepid%% *}
uipid=${uipid%% *}
printf '%s\n' 'fase,processo,pid,pss_kib,swap_pss_kib,graphics_kib,egl_kib,views,bitmap_nonmalloced_count,bitmap_nonmalloced_kib'
for phase in inicio recentes pastas painel repouso; do
    case "$phase" in
        inicio) echo "Deixe o celular na tela inicial por 10 s." >&2; sleep 10 ;;
        recentes) echo "Em 60 s, faça 20 gestos Recentes → Início. Termine no Início." >&2; sleep 60 ;;
        pastas) echo "Em 30 s, abra e feche a mesma pasta 10 vezes." >&2; sleep 30 ;;
        painel) echo "Em 30 s, abra e feche o painel 10 vezes. Termine com ele aberto." >&2; sleep 30 ;;
        repouso) echo "Feche o painel e aguarde 30 s sem tocar na tela." >&2; sleep 30 ;;
    esac
    sample "$phase" "$home" "$homepid" || exit 1
    sample "$phase" "$ui" "$uipid" || exit 1
done
echo "Concluído. Compare início e repouso em cada rodada, sem somar Graphics, EGL e bitmaps." >&2
