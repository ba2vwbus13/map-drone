#!/bin/bash
# ============================================================
# ドローン監視シミュレーション を GitHub に公開するスクリプト
#   ターミナルで  bash github_setup.sh  として実行してください。
#
#   ※ 2回目以降も実行できます(履歴を残したまま追加コミット&pushします)。
#      アップロード前に必ず内容を確認する画面が出ます。
# ============================================================
set -e

PROJECT_DIR="/home/nakahira/work/map-drone"
REPO_NAME="map-drone"
VISIBILITY="public"                 # 非公開にしたい場合は private に変更
DESCRIPTION="PX4 + Gazebo + ROS 2 によるドローン監視シミュレーション。沖縄高専周辺の陸上カバレッジ巡回と、グラスビーチ沖の海面監視をオフボード制御で自動飛行"

cd "$PROJECT_DIR"
echo "▶ 作業フォルダ: $(pwd)"
echo

# ---- GitHub CLI の確認 -------------------------------------------------
if ! command -v gh >/dev/null 2>&1; then
  echo "✗ GitHub CLI (gh) が見つかりません。先に次を実行してください:"
  echo
  echo "    sudo apt update && sudo apt install -y gh"
  echo
  exit 1
fi

if ! gh auth status >/dev/null 2>&1; then
  echo "▶ GitHubにログインします(ブラウザが開きます)"
  # -p/--git-protocol は gh 2.4 系(Ubuntu 22.04 の apt 版)に無いため、
  # 対応しているバージョンのときだけ付ける
  if gh auth login --help 2>&1 | grep -q -- '--git-protocol'; then
    gh auth login -h github.com -p https -w
  else
    gh auth login -h github.com -w
  fi
fi
gh auth setup-git                   # HTTPSでpushできるよう認証を git に連携
OWNER=$(gh api user --jq .login)
echo "✓ GitHub 認証OK: $OWNER"
echo

# ---- git リポジトリの準備(既存があれば履歴を残して再利用)-------------
if [ -d .git ]; then
  echo "▶ 既存の .git を使います(履歴は保持されます)"
else
  echo "▶ git リポジトリを新規作成します"
  git init -q -b main
fi

git config user.name  "nakahira"
git config user.email "ba2vwbus13wind@gmail.com"

# 大きな転送で切れないようにする(既定の送信バッファは1MBと小さい)
git config http.postBuffer 524288000
git config http.version HTTP/1.1
git config http.lowSpeedLimit 0
git config http.lowSpeedTime 999999

git add -A
echo
echo "▶ 以下のファイルをアップロードします"
echo "  (.gitignore により build/ install/ log/ 外部clone(px4_msgs等)"
echo "   _押入れ/ camera_captures/ *.mp4 は除外。自作コードと文書のみ)"
echo
git status --short
echo
TOTAL=$(git ls-files -z | xargs -0 -r stat -c%s 2>/dev/null | awk '{s+=$1} END {printf "%.1f MB", s/1048576}')
echo "▶ 合計サイズ: $TOTAL  /  公開設定: $VISIBILITY"
echo
read -p "この内容で GitHub に公開しますか? [y/N]: " ans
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

# ---- リモートへ push ---------------------------------------------------
if gh repo view "$REPO_NAME" >/dev/null 2>&1; then
  echo "▶ 既存のリポジトリ $REPO_NAME へ push します"
  git remote remove origin 2>/dev/null || true
  git remote add origin "https://github.com/${OWNER}/${REPO_NAME}.git"
  git push -u origin main
else
  echo "▶ リポジトリ $REPO_NAME ($VISIBILITY) を作成して push します"
  gh repo create "$REPO_NAME" --"$VISIBILITY" --source=. --remote=origin \
      --description "$DESCRIPTION" --push
fi

echo
echo "=========================================="
echo "✓ 完了しました"
gh repo view --web >/dev/null 2>&1 && echo "  ブラウザでリポジトリを開きました"
gh repo view --json url --jq '"  URL: " + .url'
echo "=========================================="
echo
echo "【次回以降、変更をアップロードするとき】"
echo "  bash \"$PROJECT_DIR/github_setup.sh\"        ← これをもう一度実行してもOK"
echo "  または直接:"
echo "  cd \"$PROJECT_DIR\" && git add -A && git commit -m \"変更内容のメモ\" && git push"
