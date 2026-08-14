# インストール手順書

このリポジトリを **clone しただけでは動かない**。シミュレータ本体(PX4)や ROS 2 など
の部品を別途インストールする必要がある。この文書はそれを最初から最後まで順に行う手順。

- **所要時間:** 約 60〜90 分(大半は PX4 のビルド待ち)
- **想定環境:** Ubuntu 22.04 LTS + NVIDIA GPU(検証機: 22.04.5 / RTX 3060 Laptop / 16コア / 62GB RAM)
- **各部品の役割**を先に理解したい場合は [構成の説明.md](構成の説明.md) を読む

---

## 0. はじめに:2つの鉄則

### 鉄則1 — ターミナルを開いたら必ず `conda deactivate`

Anaconda を使っている場合、**その Python が混ざるとビルドが不可解なエラーで失敗する**。
このプロジェクトで何度も踏んだ最大の罠。

```bash
conda deactivate          # プロンプトの (base) が消えるまで
which python3             # /usr/bin/python3 であることを確認
```

`(base)` が常に出るのが煩わしければ、恒久的に切っておく:

```bash
conda config --set auto_activate_base false
```

> 例外: `sudo apt install ...` は conda が有効でも問題ない(apt はシェルの Python を
> 見ないため)。抜く必要があるのは **ビルドと `ros2` コマンドの実行**から。

### 鉄則2 — うまくいったか毎回確かめる

各手順の末尾に **「✅ 確認」** を用意した。ここを通ってから次へ進むこと。
まとめて進めて最後に失敗すると、原因の切り分けが一気に難しくなる。

---

## 1. 下準備

```bash
conda deactivate
sudo apt update
sudo apt install -y git curl wget gnupg lsb-release build-essential python3-venv
```

**✅ 確認**

```bash
lsb_release -ds        # Ubuntu 22.04.x であること
nvidia-smi             # GPU 名とドライバが表示されること
```

`nvidia-smi` が失敗する場合は先に NVIDIA ドライバを入れる
(`ソフトウェアとアップデート → 追加のドライバー` から proprietary 版を選択 → 再起動)。

---

## 2. PX4-Autopilot(シミュレータ本体)

ドローンの頭脳と Gazebo 連携。**このプロジェクトとは別フォルダ**に置く。

```bash
conda deactivate
mkdir -p ~/work && cd ~/work
git clone https://github.com/PX4/PX4-Autopilot.git --recursive
cd PX4-Autopilot
bash ./Tools/setup/ubuntu.sh        # ツールチェーン + Gazebo Harmonic を自動導入
```

完了したら **一度ログアウト → ログイン**(グループ変更などを反映するため)。

続いて初回ビルド。**10〜20分かかる**(2回目以降は数十秒)。

```bash
cd ~/work/PX4-Autopilot
make px4_sitl gz_x500
```

`INFO [commander] Ready for takeoff!` が出れば成功。`Ctrl+C` で終了する。

**✅ 確認**

```bash
ls ~/work/PX4-Autopilot/build/px4_sitl_default/bin/px4   # 実行ファイルがある
gz sim --version                                          # Gazebo Sim 8.x (Harmonic)
```

> **補足:** 検証機の PX4 は `v1.18.0-beta1` 系。新しすぎるとトピック名などが変わる
> 場合があるため、動作を揃えたいなら `git checkout v1.16.0 && git submodule update
> --init --recursive` のようにタグを固定してもよい。

---

## 3. ROS 2 Humble

プログラム同士の通信の土台。Ubuntu 22.04 に対応するのは Humble。

```bash
sudo apt install -y software-properties-common
sudo add-apt-repository universe
sudo curl -sSL https://raw.githubusercontent.com/ros/rosdistro/master/ros.key \
     -o /usr/share/keyrings/ros-archive-keyring.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/ros-archive-keyring.gpg] http://packages.ros.org/ros2/ubuntu $(lsb_release -cs) main" \
     | sudo tee /etc/apt/sources.list.d/ros2.list > /dev/null
sudo apt update
sudo apt install -y ros-humble-desktop ros-dev-tools
sudo apt install -y ros-humble-ros-gzharmonic     # カメラ映像を ROS 2 へ渡すブリッジ
```

**✅ 確認**

```bash
source /opt/ros/humble/setup.bash
ros2 --help >/dev/null && echo "ROS 2 OK"
ros2 pkg prefix ros_gz_image                       # /opt/ros/humble と表示される
```

毎回 source するのが面倒なら `~/.bashrc` に追記してもよい:

```bash
echo "source /opt/ros/humble/setup.bash" >> ~/.bashrc
```

---

## 4. Micro XRCE-DDS Agent(PX4 ⇄ ROS 2 の通訳)

PX4 と ROS 2 は**そのままでは話が通じない**ため、この通訳が必須。apt には無いので
ソースからビルドする。

```bash
conda deactivate                      # ← 特に重要(後述の罠)
which cmake                           # /usr/bin/cmake であること
                                      # anaconda3 配下なら: sudo apt install -y cmake

mkdir -p ~/work/build && cd ~/work/build
git clone -b v2.4.3 https://github.com/eProsima/Micro-XRCE-DDS-Agent.git
cd Micro-XRCE-DDS-Agent
mkdir build && cd build
cmake ..
make -j$(nproc)
sudo make install
sudo ldconfig /usr/local/lib/
```

**✅ 確認**

```bash
which MicroXRCEAgent                  # /usr/local/bin/MicroXRCEAgent
MicroXRCEAgent udp4 -p 8888           # 待機状態になれば成功。Ctrl+C で終了
```

> **⚠️ ビルドが fmt / spdlog のエラーで失敗する場合**
> Anaconda 同梱のライブラリを拾っている。`conda deactivate` するだけでは不十分で、
> **CMake が最初に見つけたパスを記憶している**ため作り直しが要る:
> ```bash
> cd ~/work/build/Micro-XRCE-DDS-Agent
> rm -rf build && mkdir build && cd build
> cmake .. && make -j$(nproc) && sudo make install && sudo ldconfig /usr/local/lib/
> ```
> それでも駄目なら `cmake .. -DCMAKE_IGNORE_PATH=$HOME/anaconda3` を試す。

---

## 5. QGroundControl(地上局・推奨)

地図で機体を見る、手動で飛ばす、ミッションを組むためのアプリ。
**繋いでおくと「アーム拒否」問題を回避できる**ので、入れておくことを強く推奨。

```bash
sudo usermod -a -G dialout $USER
sudo apt remove -y modemmanager
sudo apt install -y gstreamer1.0-plugins-bad gstreamer1.0-libav gstreamer1.0-gl \
                    libfuse2 libxcb-xinerama0 libxkbcommon-x11-0 libxcb-cursor0

mkdir -p ~/Applications && cd ~/Applications
wget https://github.com/mavlink/qgroundcontrol/releases/download/v5.0.8/QGroundControl-x86_64.AppImage
chmod +x QGroundControl-x86_64.AppImage
```

反映のため **一度ログアウト → ログイン**。最新版は
[Releases](https://github.com/mavlink/qgroundcontrol/releases/latest) で確認できる。

### アプリ一覧に登録する(任意)

AppImage は単体ファイルなのでランチャーに出ない。登録するには:

```bash
mkdir -p ~/.local/share/icons ~/.local/share/applications
cd /tmp && ~/Applications/QGroundControl-x86_64.AppImage --appimage-extract >/dev/null
cp /tmp/squashfs-root/QGroundControl.png ~/.local/share/icons/
rm -rf /tmp/squashfs-root

cat > ~/.local/share/applications/org.mavlink.qgroundcontrol.desktop <<EOF
[Desktop Entry]
Type=Application
Name=QGroundControl
Comment=Open Source Ground Control App
Icon=$HOME/.local/share/icons/QGroundControl.png
Exec=$HOME/Applications/QGroundControl-x86_64.AppImage
Terminal=false
Categories=Utility;
EOF
```

**✅ 確認**: `~/Applications/QGroundControl-x86_64.AppImage` を実行して地図が出ること。

---

## 6. このプロジェクト(map-drone)

### 6-1. clone

```bash
cd ~/work
git clone https://github.com/<あなたのユーザー名>/map-drone.git
cd map-drone
```

### 6-2. 外部リポジトリを取得(**必須**)

`px4_msgs`(PX4 と話すための語彙集)と `px4_ros_com`(公式サンプル)は、それぞれ
独立した公式リポジトリのため**このリポジトリには含まれていない**。別途取得する。

```bash
cd ~/work/map-drone/px4_ws/src
git clone https://github.com/PX4/px4_msgs.git
git clone https://github.com/PX4/px4_ros_com.git
```

> **重要:** px4_msgs は PX4 本体とメッセージ定義が一致している必要がある。
> PX4 のバージョンを固定した場合は px4_msgs も対応ブランチに合わせる
> (例: PX4 v1.16 なら `cd px4_msgs && git checkout release/1.16`)。

### 6-3. カスタムワールドを PX4 側へ配置(**必須**)

PX4 標準ワールドは地面が半透明で、真下向きカメラだと地面が写らない。その対策として
作った不透明ワールド 2 つを、Gazebo が読める場所へコピーする。

```bash
cp ~/work/map-drone/worlds/*.sdf ~/work/PX4-Autopilot/Tools/simulation/gz/worlds/
```

### 6-4. ビルド

```bash
conda deactivate
cd ~/work/map-drone/px4_ws
source /opt/ros/humble/setup.bash
colcon build                      # 初回は px4_msgs の生成で数分かかる
```

**✅ 確認**

```bash
source ~/work/map-drone/px4_ws/install/setup.bash
ros2 pkg executables okinawa_patrol
# → camera_capture / sea_patrol / waypoint_patrol の3つが並べば成功
```

> **ビルドが `catkin_pkg` や `em` の ModuleNotFoundError で落ちる場合**は Anaconda 汚染。
> `conda deactivate` して `which python3` を確認し、`rm -rf build install log` してやり直す。

---

## 7. MAVSDK(任意 — 旧方式のスクリプトを使う場合のみ)

`px4_patrol_okinawa.py` / `px4_coverage_patrol_okinawa.py` は ROS 2 を使わず MAVSDK で
飛ばす方式。使わないなら飛ばしてよい。

```bash
conda deactivate
python3 -m venv ~/venvs/drone
source ~/venvs/drone/bin/activate
pip install mavsdk
```

> **⚠️ conda の base 環境や素の `pip3 install` で入れないこと。**
> mavsdk が要求する新しい protobuf が既存パッケージ(streamlit 等)を壊す。
> 必ず venv に隔離する。

---

## 8. 総合動作確認(実際に飛ばす)

ここまで終わったら、ターミナル 3 枚で実際に飛行させる。**各ターミナルで `conda deactivate`**。

```bash
# ── ターミナル①: シミュレータ起動(Gazebo の3D画面が開く)
cd ~/work/PX4-Autopilot
__NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia \
PX4_GZ_WORLD=lawn_opaque \
PX4_HOME_LAT=26.5246226 PX4_HOME_LON=128.0297311 PX4_HOME_ALT=50 \
  make px4_sitl gz_x500_mono_cam_down
#   → "Ready for takeoff!" が出るまで待つ

# ── ターミナル②: 通訳を起動
MicroXRCEAgent udp4 -p 8888

# ── ターミナル③: 疎通確認 → 巡回飛行
source /opt/ros/humble/setup.bash
source ~/work/map-drone/px4_ws/install/setup.bash
ros2 topic list | grep fmu          # /fmu/out/... が並べば PX4 ⇄ ROS 2 疎通OK
ros2 run okinawa_patrol waypoint_patrol
```

さらに **QGroundControl を起動**しておく(自動で機体を検出し、地図に表示される)。

**✅ 成功の判定**

ターミナル③に次のようなログが順に出て、Gazebo 上で機体が飛べば完了:

```
ルート生成: 巡回 12 点 + 帰還(高度 50.0m)
オフボードモード要求 + アーム要求
オフボード開始。離陸して WP1/14 へ
WP1/14 到達 → 次へ
...
着陸・ディスアーム確認。巡回ミッション終了
```

---

## 9. インストール時によくある失敗

| 症状 | 原因と対処 |
|---|---|
| ビルドが謎のエラーで失敗(fmt / spdlog / catkin_pkg / em など) | **ほぼ Anaconda 汚染。** `conda deactivate` → `which python3` が `/usr/bin/python3` か確認 → ビルドディレクトリを `rm -rf` して作り直す(CMake がパスを記憶しているため) |
| `MicroXRCEAgent: command not found` | 手順4が未完了、または `sudo ldconfig /usr/local/lib/` 忘れ |
| `ros2 run okinawa_patrol ...` で package not found | `source ~/work/map-drone/px4_ws/install/setup.bash` を忘れている / `colcon build` が未完了 |
| ノードが「ルート生成」の表示のまま止まる | PX4 か Agent が起動していない。`ros2 topic list \| grep fmu` で確認 |
| オフボードに入るのに離陸しない<br>(`Arming denied` / `No connection to the GCS`) | **QGroundControl を接続すれば解消。** 繋がず完全自動で飛ばす場合は PX4 起動中に次を設定:<br>`NAV_DLL_ACT=0` `COM_RCL_EXCEPT=4` `COM_ARM_WO_GPS=1`(手順は [PX4_Drone_Sim_Linux_GPU.md](PX4_Drone_Sim_Linux_GPU.md)) |
| Gazebo がカクつく / 真っ黒 | 起動コマンドの先頭に `__NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia` を付ける。`glxinfo \| grep "OpenGL renderer"` が Intel なら効果あり |
| カメラ画像に空しか写らない | ①離陸前は正常(地面が近すぎて描画されない) ②標準ワールドは地面が半透明 → `lawn_opaque` / `henoko_sea` を使う(手順6-3) |
| `import cv2` が NumPy エラーで落ちる | `~/.local` の NumPy 2.x とシステム OpenCV の衝突。実行時に `PYTHONNOUSERSITE=1` を付ける |
| PC のファンが回り続ける | Gazebo サーバが残っている。`pgrep -a "gz sim"` で確認して PID 指定で `kill` |

---

## 10. 次に読むもの

- **[README.md](README.md)** — 何をするプロジェクトか、日常的な使い方
- **[構成の説明.md](構成の説明.md)** — 各部品の役割と通信の仕組み
- **[PX4_Drone_Sim_Linux_GPU.md](PX4_Drone_Sim_Linux_GPU.md)** — 詳細手順・応用シナリオ(海面監視など)
