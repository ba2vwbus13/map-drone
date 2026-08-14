# ドローン飛行シミュレーション(Ubuntu 22.04 + NVIDIA GPU ネイティブ版)

**構成:** PX4 SITL + Gazebo Harmonic + ROS 2 Humble(すべてネイティブ)
**対象マシン:** Ubuntu 22.04.5 LTS / NVIDIA RTX 3060 Laptop GPU(ドライバ 535 導入済み)/ 16コア / 62GB RAM
**ゴール:** mac(Docker)版で構築した監視パトロールシミュレーションを、GPU 描画付きのネイティブ環境へ移行する

> mac 版では「ROS は Linux 専用」「3D 描画が Docker と相性が悪い」という2つの制約を Docker+ヘッドレスで回避していました。**この PC は Ubuntu 22.04 なので両方の制約が消えます。** Docker は使わず、PX4・Gazebo・ROS 2 をすべて直接インストールします。Gazebo の 3D 画面も GPU で快適に表示できます。

---

## mac 版からの変更点(要約)

| 項目 | mac 版(旧) | Linux 版(新) |
|------|-------------|---------------|
| 実行環境 | Docker コンテナ内 | ネイティブ(Docker 不要) |
| Gazebo 3D 画面 | 断念(ヘッドレス) | **GUI 表示、GPU アクセラレーション有効** |
| ROS 2 | コンテナ内 Humble | ネイティブ Humble(Ubuntu 22.04 の標準対応版) |
| QGC への接続指定 | `host.docker.internal` が必須 | 不要(すべて localhost で自動接続) |
| 既存の巡回スクリプト | コンテナ→Mac へ UDP 転送 | **無変更でそのまま動く**(udp://:14540) |
| ホームポジション設定 | `docker run -e PX4_HOME_LAT=...` | `PX4_HOME_LAT=... make px4_sitl gz_x500` |

---

## ⚠️ 事前の注意:Anaconda との衝突について

この PC は `python3` が Anaconda(Python 3.12)を指しています。**PX4 のビルドと ROS 2(colcon)のビルドは Ubuntu システム標準の Python 3.10 を前提**としており、Anaconda が PATH の先頭にあるとビルドが謎のエラーで失敗する定番トラブルになります。

**PX4 / ROS 2 関連の作業をするターミナルでは、必ず最初に:**

```bash
conda deactivate   # (base) 表示が消えるまで。自動activateなら↓で恒久無効化も可
# conda config --set auto_activate_base false
which python3      # /usr/bin/python3 になっていることを確認
```

MAVSDK スクリプト(後述)も conda の外で使います。base 環境に `pip install mavsdk` すると protobuf のバージョン衝突で streamlit 等が壊れるため、**システム Python ベースの venv**(`~/venvs/drone`)に入れます(Phase 1-4 参照)。

まとめると、ルールは1つ:**ドローン関連の作業はすべて `conda deactivate` してから**。

| 作業 | 環境 |
|------|------|
| PX4 ビルド / colcon ビルド / ROS 2 実行 | `conda deactivate`(システム Python) |
| MAVSDK 巡回スクリプト実行 | `conda deactivate` → `source ~/venvs/drone/bin/activate` |
| それ以外の普段の作業 | base(従来どおり) |

---

## 全体像

```
[このノートPC(Ubuntu 22.04)]
  ├─ PX4 SITL … ドローンの「頭脳」(実機と同じソフト)
  ├─ Gazebo Harmonic … 物理+3D描画(RTX 3060 で GPU レンダリング)
  ├─ QGroundControl … 地上局。地図で機体を見る/ミッション指示
  ├─ MAVSDK(Python) … 既存の巡回スクリプト px4_*_okinawa.py を実行
  └─ ROS 2 Humble + Micro XRCE-DDS Agent … 自作ノードから機体制御(Phase 2)
```

---

## Phase 0:前提ツール(所要 15〜20 分)

### 1. 基本パッケージ

```bash
sudo apt update
sudo apt install -y git curl wget gnupg lsb-release build-essential
```

### 2. QGroundControl(Linux ネイティブ)

```bash
# QGC が要求する準備(公式手順どおり)
sudo usermod -a -G dialout $USER
sudo apt remove -y modemmanager
sudo apt install -y gstreamer1.0-plugins-bad gstreamer1.0-libav gstreamer1.0-gl \
                    libfuse2 libxcb-xinerama0 libxkbcommon-x11-0 libxcb-cursor0

# AppImage をダウンロードして実行権限を付与
# (配布は GitHub Releases。旧 CloudFront の URL は 403 になるので注意)
cd ~
wget https://github.com/mavlink/qgroundcontrol/releases/download/v5.0.8/QGroundControl-x86_64.AppImage
chmod +x QGroundControl-x86_64.AppImage
```

最新版の URL は https://github.com/mavlink/qgroundcontrol/releases/latest で確認できる。
`usermod` を反映するため**一度ログアウト→ログイン**する。起動は `./QGroundControl-x86_64.AppImage`。

**(任意)アプリ一覧に登録する** — AppImage は単体実行ファイルなので、そのままではランチャーに出ない。デスクトップエントリを作ると他のアプリ同様に Super キー検索や Dock から起動できる(この PC では設定済み):

```bash
# AppImage を定位置へ移動し、同梱アイコンを取り出す
mkdir -p ~/Applications ~/.local/share/icons ~/.local/share/applications
mv ~/QGroundControl-x86_64.AppImage ~/Applications/
cd /tmp && ~/Applications/QGroundControl-x86_64.AppImage --appimage-extract >/dev/null
cp /tmp/squashfs-root/QGroundControl.png ~/.local/share/icons/
rm -rf /tmp/squashfs-root

# デスクトップエントリを作成
cat > ~/.local/share/applications/org.mavlink.qgroundcontrol.desktop <<EOF
[Desktop Entry]
Type=Application
Name=QGroundControl
GenericName=Ground Control Station
Comment=Open Source Ground Control App
Icon=$HOME/.local/share/icons/QGroundControl.png
Exec=$HOME/Applications/QGroundControl-x86_64.AppImage
Terminal=false
Categories=Utility;
EOF
```

AppImage を新しい版に差し替えるときは、同名で `~/Applications/` に置けばエントリはそのまま使える。

### 3. GPU の確認(通常は何もしなくてよい)

```bash
nvidia-smi                 # ドライバ 535 で RTX 3060 が見えることを確認(確認済み)
sudo apt install -y mesa-utils
glxinfo | grep "OpenGL renderer"
```

**この PC の確認結果:** ハイブリッドグラフィックスの **on-demand モード**(`prime-select query` → `on-demand`)で、通常は Intel UHD Graphics が描画を担当します。Gazebo を RTX 3060 で描画させるには、起動コマンドに次の 2 つの環境変数を前置きします(動作確認済み):

```bash
__NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia <起動コマンド>
```

毎回書くのが面倒なら、常時 NVIDIA で描画するモードに切り替える方法もあります(バッテリー消費は増える。要再起動):

```bash
sudo prime-select nvidia   # 戻すときは sudo prime-select on-demand
```

---

## Phase 1:とにかく飛ばす — 今度は 3D 画面付き(所要 30〜60 分、大半はビルド待ち)

### 1. PX4 を取得して開発環境をセットアップ

```bash
conda deactivate    # ← 忘れずに!

cd ~
git clone https://github.com/PX4/PX4-Autopilot.git --recursive
cd PX4-Autopilot
bash ./Tools/setup/ubuntu.sh     # ツールチェーン+Gazebo Harmonic を自動インストール
```

- 途中で sudo パスワードを聞かれる。終わったら**一度再起動(またはログインし直し)**を推奨。
- バージョンを固定したい場合:`git checkout v1.16.0 && git submodule update --init --recursive`

### 2. SITL + Gazebo を起動(沖縄高専をホームに設定)

```bash
cd ~/PX4-Autopilot
__NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia \
PX4_HOME_LAT=26.5246226 PX4_HOME_LON=128.0297311 PX4_HOME_ALT=50 \
  make px4_sitl gz_x500
```

- 先頭の `__NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia` は、この PC(on-demand モードのハイブリッド構成)で Gazebo を RTX 3060 に描画させるための指定(Phase 0-3 参照)。
- 初回はビルドで 10〜20 分(16コアなので速い)。2回目以降は数十秒。
- **Gazebo のウィンドウが開き、x500 クアッドコプターが 3D 表示される**(mac 版で諦めた部分)。
- コンソールに `Ready for takeoff!` が出れば成功。
- 3D 画面が不要な時(バッテリー節約・SSH 越しなど)は mac 版同様 `HEADLESS=1 make px4_sitl gz_x500` でヘッドレス起動も可能。

### 3. QGroundControl で接続して離陸

アプリ一覧の「QGroundControl」から起動するだけ(またはターミナルで `~/Applications/QGroundControl-x86_64.AppImage`)。**localhost:14550 を自動検出**して地図に機体が表示される(mac 版のような接続先指定は一切不要)。Takeoff スライダーで離陸、地図クリックで移動、Land で着陸。

### 4. 既存の監視パトロールスクリプトを動かす

`px4_patrol_okinawa.py` / `px4_coverage_patrol_okinawa.py` は `udp://:14540` に接続する作りなので、**コードの変更は不要**。ネイティブ PX4 SITL は localhost:14540 へ自動で MAVLink を流します。

> **注意:** Anaconda の base 環境に `pip3 install mavsdk` すると、mavsdk が要求する protobuf 7 系が streamlit(protobuf<7 を要求)と衝突して base 環境を壊します。また `pip3 install --user` も `~/.local` 経由で ROS 2 側と衝突しうるため避けます。**conda を抜けた上で、システム Python ベースの venv** にインストールしてください(ドローン関連はすべて conda の外、で統一)。

```bash
# 初回のみ:venv を作成して mavsdk をインストール
conda deactivate
sudo apt install -y python3-venv
python3 -m venv ~/venvs/drone
source ~/venvs/drone/bin/activate
pip install mavsdk

# 実行(2回目以降は conda deactivate → source で venv に入ってから)
cd ~/work/map-drone
python px4_coverage_patrol_okinawa.py
```

Gazebo の 3D 画面と QGC の地図の両方で、芝刈りパターンの巡回を眺められます。

### 5. 終了

PX4 のターミナルで `Ctrl+C`。Gazebo も一緒に終了します。

---

## Phase 2:ROS 2 から機体を制御する

構成は mac 版と同じ思想(`ROS 2 ノード ⇄ Micro XRCE-DDS Agent(:8888)⇄ PX4 SITL`)ですが、全部ネイティブなのでコンテナ集約テクニックは不要です。

### 1. ROS 2 Humble をインストール(Ubuntu 22.04 の標準対応版)

> この手順は全部 `sudo apt` なので **conda が有効なままでも問題ない**(apt はシェルの Python を参照しない)。conda を抜く必要があるのは、この後の Agent ビルド・colcon ビルド・`ros2` コマンド実行から。

```bash
sudo apt install -y software-properties-common
sudo add-apt-repository universe
sudo curl -sSL https://raw.githubusercontent.com/ros/rosdistro/master/ros.key \
     -o /usr/share/keyrings/ros-archive-keyring.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/ros-archive-keyring.gpg] http://packages.ros.org/ros2/ubuntu $(lsb_release -cs) main" \
     | sudo tee /etc/apt/sources.list.d/ros2.list > /dev/null
sudo apt update
sudo apt install -y ros-humble-desktop ros-dev-tools
```

### 2. Micro XRCE-DDS Agent をビルド

```bash
conda deactivate

cd ~
git clone -b v2.4.3 https://github.com/eProsima/Micro-XRCE-DDS-Agent.git
cd Micro-XRCE-DDS-Agent
mkdir build && cd build
cmake ..
make -j$(nproc)
sudo make install
sudo ldconfig /usr/local/lib/
```

### 3. ROS 2 ワークスペースを作成(px4_msgs / px4_ros_com)

```bash
conda deactivate

mkdir -p ~/work/map-drone/px4_ws/src && cd ~/work/map-drone/px4_ws/src
git clone https://github.com/PX4/px4_msgs.git
git clone https://github.com/PX4/px4_ros_com.git
cd ~/work/map-drone/px4_ws
source /opt/ros/humble/setup.bash
colcon build
```

> px4_msgs は PX4 本体とメッセージ定義が一致している必要があります。PX4 を v1.16.0 に固定した場合は px4_msgs も対応ブランチ(`release/1.16`)を checkout してください。

### 4. 3枚のターミナルで起動(すべて `conda deactivate` してから)

```bash
# ── ターミナル1:PX4 + Gazebo
cd ~/PX4-Autopilot
__NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia \
PX4_HOME_LAT=26.5246226 PX4_HOME_LON=128.0297311 PX4_HOME_ALT=50 \
  make px4_sitl gz_x500

# ── ターミナル2:DDS Agent
MicroXRCEAgent udp4 -p 8888

# ── ターミナル3:ROS 2
source /opt/ros/humble/setup.bash
source ~/work/map-drone/px4_ws/install/setup.bash
ros2 topic list | grep fmu
ros2 topic echo /fmu/out/vehicle_local_position
```

`/fmu/out/...` が流れてくれば ROS 2 ↔ PX4 接続成立。mac 版と同じく
`ros2 run px4_ros_com offboard_control` で offboard 制御サンプルを試せます。

### 5. ウェイポイント巡回を ROS 2 ノードで実行(オフボード制御)

MAVSDK 版と同じ芝刈りカバレッジルートを ROS 2 オフボード制御で飛ばすパッケージ
`okinawa_patrol` をワークスペース(`px4_ws/src/okinawa_patrol/`)に用意済み。
ミッションアップロード方式と違い、ノードが 10Hz で位置目標を送り続けて誘導するため、
飛行中の動的な経路変更(カメラ検知で寄り道など)に発展させやすい。

```bash
# ビルド(初回・コード変更時のみ。conda deactivate してから)
cd ~/work/map-drone/px4_ws
source /opt/ros/humble/setup.bash
colcon build --packages-select okinawa_patrol

# 実行(PX4 SITL と MicroXRCEAgent が動いている状態で)
source install/setup.bash
ros2 run okinawa_patrol waypoint_patrol
```

- 離陸 → 12 ウェイポイント巡回 → 帰還 → 着陸 まで自動。進行状況はログに出る。
- PX4 のローカル座標原点 = 起動地点(沖縄高専)なので、GPS 変換なしで
  (north, east) [m] をそのまま目標位置に使っている。
- パラメータ(領域サイズ・監視半径・高度など)は
  `src/okinawa_patrol/okinawa_patrol/waypoint_patrol.py` の冒頭で変更 → 再ビルド。

毎回 source するのが面倒なら `~/.bashrc` に追記:

```bash
echo "source /opt/ros/humble/setup.bash" >> ~/.bashrc
echo "source ~/work/map-drone/px4_ws/install/setup.bash" >> ~/.bashrc
```

---

## カメラ付き機体で地上映像を取得する(検証済み)

真下向きカメラ搭載の `gz_x500_mono_cam_down` を使う。**検証時に判明した 2 つの罠**への対処込みの手順:

1. **PX4 標準ワールド(lawn 等)は地面が半透明(α=0.5)**で、真上からの垂直視だと描画されず空だけが写る。→ 地面を不透明にした `lawn_opaque` ワールドを `PX4-Autopilot/Tools/simulation/gz/worlds/lawn_opaque.sdf` に作成済み。
2. **接地中はカメラの near クリップ(0.1m)より地面が近い**(機体上のカメラ→地面 約 9cm)ため、離陸前の映像には空(スカイドームの底の渦巻き模様)が写る。異常ではなく、高度を取れば正常に地面が写る。

```bash
# ① カメラ付き機体で SITL 起動(conda deactivate してから)
cd ~/work/PX4-Autopilot
__NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia \
PX4_GZ_WORLD=lawn_opaque \
PX4_HOME_LAT=26.5246226 PX4_HOME_LON=128.0297311 PX4_HOME_ALT=50 \
  make px4_sitl gz_x500_mono_cam_down

# ② 映像の PNG 連続保存(別ターミナル)
cd ~/work/map-drone
PYTHONNOUSERSITE=1 python3 capture_camera.py 2 40   # 2秒間隔で40枚 → camera_captures/

# ③ 飛ばす(別ターミナル。Agent 起動 → 巡回ノード実行は Phase 2-5 と同じ)
```

- `PYTHONNOUSERSITE=1` は必須(`~/.local` の新しい protobuf が gz の Python バインディングと衝突するため)。
- Gazebo の GUI でライブ映像を見るには、右上「⋮」→ プラグイン一覧から **Image Display** を追加してカメラトピックを選ぶ。
- カメラは 1280×960。ワールドを変えた場合は `CAMERA_TOPIC` 環境変数でトピックを上書きして capture_camera.py を実行。

### ROS 2 経由での映像取得(rclpy + cv_bridge 版、検証済み)

`ros-humble-ros-gzharmonic` 導入済みなら、Gazebo 直結ではなく ROS 2 の標準的な
画像パイプラインで映像を扱える。rqt_image_view や画像処理ノードへの発展はこちらが本筋。

```bash
# ① Gazebo → ROS 2 の画像ブリッジ(SITL 起動後、別ターミナル)
source /opt/ros/humble/setup.bash
ros2 run ros_gz_image image_bridge \
  /world/lawn_opaque/model/x500_mono_cam_down_0/link/camera_link/sensor/camera/image

# ② ROS 2 キャプチャノード(さらに別ターミナル)
source /opt/ros/humble/setup.bash
source ~/work/map-drone/px4_ws/install/setup.bash
PYTHONNOUSERSITE=1 ros2 run okinawa_patrol camera_capture
# パラメータ例: --ros-args -p interval_s:=1.0 -p max_frames:=20 -p topic:=... -p out_dir:=...
```

- ソースは `px4_ws/src/okinawa_patrol/okinawa_patrol/camera_capture.py`。
  `sensor_msgs/msg/Image` を購読 → cv_bridge で OpenCV 画像化 → PNG 保存。
- **`PYTHONNOUSERSITE=1` が必要**: `~/.local` の NumPy 2.x が、NumPy 1.x 前提の
  システム OpenCV と衝突するため(gz 直結版の protobuf 衝突と同根)。
- ライブ表示(ブリッジ起動中に別ターミナルで。`rqt_image_view` 単体コマンドは存在しない):
  `PYTHONNOUSERSITE=1 ros2 run rqt_image_view rqt_image_view` → ドロップダウンでトピック選択。
  ブリッジ不要の代替: Gazebo GUI 右上「⋮」→ Image Display プラグイン。

## 応用シナリオ:グラスビーチ沖の海面監視(検証済み)

名護市豊原のシーグラスビーチ(クンジタ浜)の砂浜から離陸し、沖合の海面を芝刈り
パターンで巡回して真下カメラで監視するシナリオ。漂流物・油膜・不審船などの海面
監視を想定。**全工程をこの PC で実飛行・撮影して動作確認済み。**

実座標と海岸線の向き(地図で確認):
- **ホーム=クンジタ浜** 約 `26.5472N, 128.0540E`(名護市豊原の海岸)。
- この浜の**海岸線はほぼ東西で、海は南側**に広がる。したがって監視領域は離陸点
  から**南(方位角 180°)へオフセット**し、掃引線を海岸線に平行(東西)に張る。
- **QGC の地図(実地図タイル)と Gazebo ワールドは無関係**:QGC は PX4_HOME の
  実座標を実衛星写真に重ねて表示するだけ。ホーム座標を実際の浜に合わせたことで、
  QGC 上でも砂浜から離陸→海上を飛ぶように見える(以前は海の上が離陸点だった)。

構成要素:
- **専用ワールド** `henoko_sea`(`Tools/simulation/gz/worlds/henoko_sea.sdf`):
  地面を海色(不透明)に、**北(陸側)に砂浜の帯**を配置(汀線=原点付近)。合成
  ワールドなので現実座標とは無関係だが、飛行方向(南=海)と整合させてある。
- **巡回ノード** `sea_patrol`(`px4_ws/src/okinawa_patrol/okinawa_patrol/sea_patrol.py`):
  監視領域を**海への方位角(既定 180°=南)+距離**で離陸点からオフセットして配置し、
  掃引線を海岸線に平行に張って砂浜から沖へ展開 → 帰還 → 着陸。方位角・領域サイズ・
  高度はすべてパラメータ化(北向きの海岸なら `seaward_bearing_deg:=0` などで再利用可)。

起動(4ターミナル、すべて `conda deactivate` 後):

```bash
# ① SITL(海ワールド+真下カメラ機体、ホーム=クンジタ浜)
cd ~/work/PX4-Autopilot
__NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia \
PX4_GZ_WORLD=henoko_sea \
PX4_HOME_LAT=26.5472 PX4_HOME_LON=128.0540 PX4_HOME_ALT=3 \
  make px4_sitl gz_x500_mono_cam_down

# ② DDS Agent
MicroXRCEAgent udp4 -p 8888

# ③ 海面キャプチャ(gz 直結。ROS2経由なら image_bridge + camera_capture)
cd ~/work/map-drone
CAMERA_TOPIC=/world/henoko_sea/model/x500_mono_cam_down_0/link/camera_link/sensor/camera/image \
PYTHONNOUSERSITE=1 python3 capture_camera.py 2 80

# ④ 海上巡回飛行
source /opt/ros/humble/setup.bash && source ~/work/map-drone/px4_ws/install/setup.bash
ros2 run okinawa_patrol sea_patrol
# 海の方角・領域の調整例:
#   --ros-args -p seaward_bearing_deg:=180.0 -p near_offset_m:=50.0 \
#              -p cross_shore_m:=140.0 -p along_shore_m:=240.0 -p altitude_m:=40.0
```

> ⚠️ **ヘッドレス自律飛行でのアーム拒否**(重要・再利用可):QGC を繋がずに
> `HEADLESS=1`(や `bin/px4` 直接起動)で飛ばすと、`Preflight Fail: No connection
> to the GCS` → `Arming denied` でアームが拒否され、オフボードに入っても離陸しない。
> QGC を接続すれば解消するが、完全自動で飛ばすなら次のパラメータを一度設定する:
>
> ```bash
> # PX4 SITL 起動中に(pymavlink は ~/.local にあるため PYTHONNOUSERSITE は付けない)
> python3 - <<'PY'
> from pymavlink import mavutil; import time
> m = mavutil.mavlink_connection('udpin:0.0.0.0:14540'); m.wait_heartbeat(timeout=15)
> for k,v in [('NAV_DLL_ACT',0),('COM_RCL_EXCEPT',4),('COM_ARM_WO_GPS',1)]:
>     m.mav.param_set_send(m.target_system,m.target_component,k.encode(),
>                          float(v),mavutil.mavlink.MAV_PARAM_TYPE_INT32); time.sleep(0.4)
> print('done')
> PY
> ```
>
> `make px4_sitl` で普通に起動して QGC を繋ぐ場合は不要。上の①の make 起動でも
> QGC 未接続なら同様に必要になる点に注意。

撮影結果(検証時):離陸〜移動中のフレームは海面+水平線、掃引線上(定点)では
真下いっぱいに海面が写る。全 80 枚を `camera_captures/` に保存して確認済み。

## GPU を活かす発展(Linux 版ならでは)

mac 版では物理計算だけでしたが、GPU があるとシミュレーションの中身を大きく拡張できます。監視シミュレーションの発展先として:

1. **カメラセンサ付き機体**:`make px4_sitl gz_x500_mono_cam` で下向きカメラ付き x500 を起動。映像は GPU でレンダリングされ、ROS 2 トピックとして取得可能(`ros2_gz_bridge` 経由)。「監視半径 20m」を仮想カメラの視野として実際に映像化できる。
2. **深度カメラ / LiDAR**:`gz_x500_depth` などのバリアントで障害物検知・SLAM へ発展。
3. **映像の物体検出**:カメラ映像に YOLO 等を掛けて「監視対象の検出」までシミュレーション内で完結(RTX 3060 6GB で十分動く)。
4. **世界(ワールド)の作り込み**:Gazebo Harmonic のワールドに建物や地形を配置し、監視対象エリアを再現。

---

## トラブルシュート

| 症状 | 対処 |
|------|------|
| PX4 や colcon のビルドが失敗する | ほぼ Anaconda が原因。`conda deactivate` して `which python3` が `/usr/bin/python3` か確認。ダメなら `pip3 cache purge` 後にやり直し |
| Gazebo の画面がカクつく/真っ黒 | `glxinfo \| grep renderer` で NVIDIA になっているか確認。iGPU なら `__NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia` を前置き |
| QGC に機体が出ない | PX4 が `Ready for takeoff!` まで起動しているか / `lsof -i:14550` でポート競合確認 / QGC の Comm Links に UDP:14550 を手動追加 |
| QGC が AppImage ごと起動しない | `libfuse2` が入っているか / `--appimage-extract-and-run` を付けて起動 |
| `ros2 topic list` に /fmu が出ない | Agent(`MicroXRCEAgent udp4 -p 8888`)が先に死んでいないか / PX4 起動後に Agent を上げ直す / px4_msgs のバージョンが PX4 本体と一致しているか |
| MAVSDK スクリプトが接続待ちのまま | PX4 SITL が起動済みか / 同時に QGC も 14540 を掴んでいないか(通常は共存可) |
| `pip install mavsdk` で protobuf の依存衝突(streamlit 等) | conda の base 環境に入れたのが原因。`pip3 uninstall -y mavsdk && pip3 install "protobuf==3.20.3"` で base を復旧し、venv(`~/venvs/drone`)に入れ直す |
| シリアルポート関連の警告 | 実機を繋いでいなければ無視してよい。`dialout` グループ反映には再ログインが必要 |

---

## 学習の進め方(mac 版からの続き)

1. **Phase 1** で Gazebo 3D 画面を見ながら QGC 離陸・着陸を再体験(mac 版との描画の違いを確認)。
2. 既存の **芝刈りカバレッジ巡回**(`px4_coverage_patrol_okinawa.py`)を無変更で再実行。
3. **Phase 2** で ROS 2 トピック購読 → offboard サンプル → MAVSDK 版巡回の ROS 2 ノード化。
4. カメラ付き機体(`gz_x500_mono_cam`)で「監視映像」を取得し、GPU を使った画像処理へ発展。

---

## 参考リンク

- PX4 Ubuntu 開発環境:https://docs.px4.io/main/en/dev_setup/dev_env_linux_ubuntu.html
- PX4 Gazebo シミュレーション:https://docs.px4.io/main/en/sim_gazebo_gz/
- PX4 ROS 2 ユーザーガイド(uXRCE-DDS):https://docs.px4.io/main/en/ros2/user_guide.html
- ROS 2 Humble インストール:https://docs.ros.org/en/humble/Installation/Ubuntu-Install-Debs.html
- QGroundControl Linux ダウンロード:https://docs.qgroundcontrol.com/master/en/qgc-user-guide/getting_started/download_and_install.html
- MAVSDK-Python:https://github.com/mavlink/MAVSDK-Python
