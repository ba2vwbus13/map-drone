#!/bin/bash
# ============================================================
# ドローン監視シミュレーション を GitHub にアップロードするスクリプト
#   ターミナルで  bash github_setup.sh  として実行してください。
#
#   ・初回:  リポジトリを作成して push します
#   ・2回目以降: 変更をコミットして push します(履歴は保持されます)
#   ・すでに設定済みの送信先(origin)があれば、それをそのまま使います
# ============================================================
set -e

PROJECT_DIR="/home/nakahira/work/map-drone"
REPO_NAME="map-drone"
VISIBILITY="public"                 # 初回作成時のみ有効。非公開にするなら private
DESCRIPTION="PX4 + Gazebo + ROS 2 によるドローン監視シミュレーション。沖縄高専周辺の陸上カバレッジ巡回と、グラスビーチ沖の海面監視をオフボード制御で自動飛行"

cd "$PROJECT_DIR"
echo "▶ 作業フォルダ: $(pwd)"
echo

# ---- git リポジトリの準備 ---------------------------------------------
if [ ! -d .git ]; then
  echo "▶ git リポジトリを新規作成します"
  git init -q -b main
fi

git config user.name  "nakahira"
git config user.email "ba2vwbus13wind@gmail.com"
git config http.postBuffer 524288000     # 大きな転送で切れないように

# ---- 送信先(origin)の決定 -------------------------------------------
#   既に設定済みならそれを尊重する(アカウントの取り違えを防ぐ)
EXISTING_REMOTE=$(git remote get-url origin 2>/dev/null || true)

if [ -n "$EXISTING_REMOTE" ]; then
  REMOTE_URL="$EXISTING_REMOTE"
  echo "✓ 送信先(設定済み): $REMOTE_URL"
else
  # 未設定なら gh の認証情報から決める
  if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
    GH_USER=$(gh api user --jq .login)
    REMOTE_URL="https://github.com/${GH_USER}/${REPO_NAME}.git"
    echo "✓ GitHub 認証OK: $GH_USER"
  else
    echo "✗ 送信先が未設定で、GitHub CLI にもログインしていません。"
    echo "  次のいずれかを実行してください:"
    echo "    gh auth login -h github.com -w      ← ブラウザにコードを入力する方式"
    echo "    git remote add origin <リポジトリのURL>"
    exit 1
  fi
fi
echo

# ---- 内容の確認 --------------------------------------------------------
git add -A
echo "▶ 以下の内容をアップロードします"
echo "  (.gitignore により build/ install/ log/ 外部clone(px4_msgs等)"
echo "   _押入れ/ camera_captures/ *.mp4 は除外)"
echo
git -c core.quotepath=false status --short
echo
TOTAL=$(git ls-files -z | xargs -0 -r stat -c%s 2>/dev/null | awk '{s+=$1} END {printf "%.2f MB", s/1048576}')
echo "▶ 合計 $(git ls-files | wc -l) ファイル / $TOTAL"
echo "▶ 送信先: $REMOTE_URL"
echo
read -p "この内容で GitHub にアップロードしますか? [y/N]: " ans
case "$ans" in
  [yY]*) ;;
  *) echo "中止しました。"; exit 1 ;;
esac

# ---- コミット ----------------------------------------------------------
if git diff --cached --quiet 2>/dev/null; then
  echo "▶ 変更なし(コミットをスキップします)"
else
  if git rev-parse HEAD >/dev/null 2>&1; then
    read -p "コミットメッセージ(空欄なら「更新」): " MSG
    git commit -q -m "${MSG:-更新}"
  else
    git commit -q -m "ドローン監視シミュレーション: 初回コミット

PX4 SITL + Gazebo Harmonic + ROS 2 Humble によるドローン監視シミュレーション。
- 陸上カバレッジ巡回: 沖縄高専周辺 200m 四方を監視半径 20m で網羅(芝刈りパターン)
- 海面監視: 名護市クンジタ浜の砂浜から離陸し沖合を巡回(実際の海岸線の向きに対応)
- uXRCE-DDS 経由のオフボード制御で離陸→巡回→帰還→着陸まで全自動
- 真下向きカメラの映像取得(Gazebo直結 / ros_gz ブリッジ経由の2方式)
- Ubuntu 22.04 + RTX 3060 上にネイティブ構築(Mac + Docker 版から移行)"
  fi
  echo "✓ コミット完了"
fi
echo

# ---- リポジトリが無ければ作成(gh がある場合)-------------------------
if [ -z "$EXISTING_REMOTE" ]; then
  if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1 \
     && ! gh repo view "$REPO_NAME" >/dev/null 2>&1; then
    echo "▶ リポジトリ $REPO_NAME ($VISIBILITY) を作成します"
    gh repo create "$REPO_NAME" --"$VISIBILITY" --description "$DESCRIPTION" >/dev/null
  fi
  git remote add origin "$REMOTE_URL"
fi

# ---- push --------------------------------------------------------------
echo "▶ push します"
git push -u origin main

GH_URL=$(echo "$REMOTE_URL" | sed -e 's/\.git$//' -e 's#git@github.com:#https://github.com/#')
echo
echo "=========================================="
echo "✓ 完了しました"
echo "  URL: $GH_URL"
echo "=========================================="
echo
echo "【次回以降、変更をアップロードするとき】"
echo "  bash \"$PROJECT_DIR/github_setup.sh\"   ← これをもう一度実行するだけ"
