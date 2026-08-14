#!/bin/bash
# 画面録画(GPU=NVENC エンコード。X11 セッション用)
# 使い方:  ./record_screen.sh [対象] [出力.mp4] [秒数]
#   対象:  all            … 画面全体(既定)
#          laptop|primary … プライマリ(ノート)モニタ
#          external       … 外部モニタ(あれば)
#          <モニタ名>      … 例 eDP-1 / HDMI-1-0(xrandr の名前を直接指定)
#   例:   ./record_screen.sh laptop demo.mp4 240   # ノート画面を240秒録画し自動停止
#         ./record_screen.sh all demo.mp4          # 全体を手動停止(q / Ctrl+C)
#
# モニタの解像度・配置は実行時に xrandr で自動取得する(構成が変わっても追従)。

MON=${1:-all}
OUT=${2:-$HOME/work/map-drone/demo_$(date +%Y%m%d_%H%M%S).mp4}
DUR=${3:-}
DISP=${DISPLAY:-:1}

# --- ffmpeg を確実に見つける(この PC では Anaconda 側にのみ存在)-----------
FFMPEG=$(command -v ffmpeg 2>/dev/null)
[ -z "$FFMPEG" ] && [ -x "$HOME/anaconda3/bin/ffmpeg" ] && FFMPEG="$HOME/anaconda3/bin/ffmpeg"
if [ -z "$FFMPEG" ]; then
  echo "エラー: ffmpeg が見つかりません(録画端末では conda を抜かずに実行するか、" >&2
  echo "        sudo apt install -y ffmpeg でシステムに導入)" >&2
  exit 1
fi

# --- 録画対象の解像度・オフセットを xrandr から解決 -------------------------
primary_name() { xrandr -display "$DISP" --listmonitors 2>/dev/null | awk '/\*/{print $NF; exit}'; }
monitor_geom() { # $1=モニタ名 → "WxH+X+Y"(mm 部分を除去)
  xrandr -display "$DISP" --listmonitors 2>/dev/null | \
    awk -v n="$1" '$NF==n{g=$3; gsub(/\/[0-9]+/,"",g); print g}'
}

case "$MON" in
  all)
    SIZE=$(xdpyinfo -display "$DISP" 2>/dev/null | awk '/dimensions:/{print $2}')
    OFF=0,0 ;;
  laptop|primary|"")
    TARGET=$(primary_name) ;;
  external)
    P=$(primary_name)
    TARGET=$(xrandr -display "$DISP" --listmonitors 2>/dev/null | awk -v p="$P" 'NR>1 && $NF!=p{print $NF; exit}')
    if [ -z "$TARGET" ]; then echo "外部モニタなし。プライマリを録画します。" >&2; TARGET=$P; fi ;;
  *)
    TARGET="$MON" ;;   # xrandr のモニタ名を直接指定
esac

if [ "$MON" != all ]; then
  G=$(monitor_geom "$TARGET")
  if [ -z "$G" ]; then
    echo "モニタ '$TARGET' が見つかりません。利用可能:" >&2
    xrandr -display "$DISP" --listmonitors 2>/dev/null | awk 'NR>1{print "  "$NF}' >&2
    exit 1
  fi
  SIZE=${G%%+*}          # WxH
  rest=${G#*+}           # X+Y
  OFF=${rest//+/,}       # X,Y
fi

if [ -z "$SIZE" ]; then echo "画面サイズを取得できませんでした" >&2; exit 1; fi

# --- 秒数指定があれば自動停止 ----------------------------------------------
TOPT=""
if [ -n "$DUR" ]; then
  TOPT="-t $DUR"
  echo "録画開始: $MON ($SIZE @ +$OFF) → $OUT （$DUR 秒で自動停止）"
else
  echo "録画開始: $MON ($SIZE @ +$OFF) → $OUT"
  echo "停止するには、この端末を選択して q を押す(または Ctrl+C)"
fi

# エンコーダ: 既定は CPU の libx264(確実に動く)。GPU を試すなら ENCODER=nvenc。
# ※ この PC の Anaconda ffmpeg は NVENC の CUDA 初期化に失敗する(ドライバ/CUDA
#   ライブラリ不整合)ため既定は libx264。1920x1080/30fps は 16 コアで余裕。
if [ "${ENCODER:-x264}" = "nvenc" ]; then
  VOPT="-c:v h264_nvenc -preset p5 -cq 23"
else
  VOPT="-c:v libx264 -preset veryfast -crf 23"
fi

"$FFMPEG" -hide_banner -y \
  -f x11grab -framerate 30 -video_size "$SIZE" -i "${DISP}.0+${OFF}" \
  $TOPT $VOPT -pix_fmt yuv420p \
  "$OUT"
RC=$?

if [ "$RC" -eq 0 ] && [ -s "$OUT" ]; then
  echo "保存しました: $OUT ($(du -h "$OUT" | cut -f1))"
else
  echo "録画に失敗しました(ffmpeg 終了コード $RC)。上のログを確認してください。" >&2
  exit 1
fi
