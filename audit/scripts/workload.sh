#!/system/bin/sh
# Repeatable workloads. Usage: su -c 'sh workload.sh <kind> <N>'
#   recents   N x (open Recents -> return Home)              [T2: i launcher Recents fly, finding #1]
#   genie     N x (tap icon at ICON_X,ICON_Y -> close by home gesture)  [T3: Genie, findings #2/#5]
#   rebuild   N x (toggle night mode)  -> forces workspace / folder icon re-inflation  [T4: fbMap, finding #3]
#   longpress N x (long-press icon at ICON_X,ICON_Y -> back)  [iOS Notifications popup RenderEffect]
#   shade     N x (expand / collapse the notification shade)  [Liquid Glass / Control Center captures]
# Screen size defaults to 1080x2340; override W/H. Keep the screen on (Settings -> screen timeout 10 min).
. "$(dirname "$0")/common.sh"; need_root
k=$1; n=${2:-20}; W=${W:-1080}; H=${H:-2340}
ICON_X=${ICON_X:-$((W/2))}; ICON_Y=${ICON_Y:-$((H*3/4))}
home_gesture() { input swipe $((W/2)) $((H-5)) $((W/2)) $((H*45/100)) 180; }
input keyevent KEYCODE_WAKEUP; input keyevent KEYCODE_HOME; sleep 2
i=0
while [ $i -lt "$n" ]; do
  case $k in
    recents)   input keyevent KEYCODE_APP_SWITCH; sleep 1.5
               if [ "${MODE:-key}" = swipe ]; then home_gesture; else input keyevent KEYCODE_HOME; fi; sleep 2.5 ;;
    genie)     input tap $ICON_X $ICON_Y; sleep 2.0; home_gesture; sleep 2.0 ;;
    rebuild)   cmd uimode night yes; sleep 4; cmd uimode night no; sleep 4 ;;
    longpress) input swipe $ICON_X $ICON_Y $ICON_X $ICON_Y 900; sleep 1.2; input keyevent KEYCODE_BACK; sleep 1 ;;
    shade)     cmd statusbar expand-notifications; sleep 2; cmd statusbar collapse; sleep 1.5 ;;
    *) echo "unknown workload $k"; exit 1 ;;
  esac
  i=$((i+1)); [ $((i % 10)) = 0 ] && echo "$k: $i/$n"
done
