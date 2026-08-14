# ドローン監視シミュレーション(PX4 + Gazebo + ROS 2)

沖縄高専周辺および近隣の海岸を対象に、**ドローンで領域をくまなく監視する飛行**を
シミュレーションするプロジェクト。実機なしで、飛行制御・経路設計・カメラ映像取得
までを PC 上で完結させる。

- **最終更新:** 2026-07-22(この README は 2026-08-13 に整理・作成)
- **実行環境:** Ubuntu 22.04 / RTX 3060 Laptop / ROS 2 Humble / PX4 v1.18.0-beta1 / Gazebo Harmonic 8.14
- **状態:** 陸上巡回・海上巡回・カメラ映像取得・画面録画まで**すべて実飛行で動作確認済み**

---

## 1. このプロジェクトは何をするものか

「監視半径のあるドローンで、ある領域を隙間なく見て回るには、どう飛べばよいか」を
設計し、実際に飛ばして検証する。経路は**芝刈り(boustrophedon)パターン** — 帯状に
往復しながら領域を塗りつぶす方式で、センサ半径から線の間隔を計算して自動生成する。

シナリオは 2 つある。

| シナリオ | 内容 | ノード |
|---|---|---|
| **陸上カバレッジ巡回** | 沖縄高専(26.5246N, 128.0297E)を中心とした 200m 四方を、監視半径 20m で網羅 | `waypoint_patrol` |
| **海面監視** | 名護市豊原のシーグラスビーチ(クンジタ浜, 26.5472N, 128.0540E)の砂浜から離陸し、沖合の海面を巡回。漂流物・油膜などの監視を想定 | `sea_patrol` |

海面監視は**実際の海岸線の向きに合わせてある**(この浜は海岸線が東西・海は南側)。
そのため QGroundControl の地図(実衛星写真)上でも、砂浜から離陸して海上を飛ぶ。

### 経緯(なぜこの構成か)

もともと **Mac + Docker** で始めたが、描画が重く ROS も動かしづらかったため、
**GPU 付き Linux ノート PC へ移行**した。Docker をやめて全部ネイティブにしたことで、
3D 画面も ROS 2 も素直に動くようになった。Mac 時代の資料は `_押入れ/mac時代/` にある。

---

## 2. すぐ動かす(クイックスタート)

**大前提:どのターミナルも、開いたらまず `conda deactivate`**(プロンプトの `(base)`
が消えるまで)。Anaconda の Python が混ざるとビルドも ROS も壊れる。
例外は録画ターミナルだけ(ffmpeg が Anaconda 側にあるため、抜かなくてよい)。

### 陸上カバレッジ巡回

```bash
# ターミナル①: SITL(Gazebo 3D画面つき)
cd ~/work/PX4-Autopilot
__NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia \
PX4_GZ_WORLD=lawn_opaque \
PX4_HOME_LAT=26.5246226 PX4_HOME_LON=128.0297311 PX4_HOME_ALT=50 \
  make px4_sitl gz_x500_mono_cam_down

# ターミナル②: PX4 と ROS 2 をつなぐブリッジ
MicroXRCEAgent udp4 -p 8888

# ターミナル③: 巡回ノード(離陸→12点巡回→帰還→着陸→自動終了)
source /opt/ros/humble/setup.bash
source ~/work/map-drone/px4_ws/install/setup.bash
ros2 run okinawa_patrol waypoint_patrol
```

### 海面監視

①のワールドとホーム座標、③のノードを変えるだけ。

```bash
# ①
PX4_GZ_WORLD=henoko_sea \
PX4_HOME_LAT=26.5472 PX4_HOME_LON=128.0540 PX4_HOME_ALT=3 \
  make px4_sitl gz_x500_mono_cam_down
# ③
ros2 run okinawa_patrol sea_patrol
```

### QGroundControl(地図で見る/推奨)

アプリ一覧から起動するだけで自動接続する。**QGC を繋いでおくとアーム拒否問題
(後述)が起きない**ので、基本つないでおくのがよい。

---

## 3. カメラ映像を取る

真下向きカメラ搭載機(`gz_x500_mono_cam_down`)で飛ばしている前提。2 通りある。

### A. かんたん(Gazebo 直結・ROS 2 不要)

```bash
cd ~/work/map-drone
CAMERA_TOPIC=/world/henoko_sea/model/x500_mono_cam_down_0/link/camera_link/sensor/camera/image \
PYTHONNOUSERSITE=1 python3 capture_camera.py 2 80    # 2秒間隔で80枚
```

### B. ROS 2 経由(画像処理へ発展させるならこちら)

```bash
# ブリッジ(Gazebo → ROS 2)
ros2 run ros_gz_image image_bridge \
  /world/henoko_sea/model/x500_mono_cam_down_0/link/camera_link/sensor/camera/image

# 保存ノード
PYTHONNOUSERSITE=1 ros2 run okinawa_patrol camera_capture

# ライブ表示(単体コマンド rqt_image_view は存在しない点に注意)
PYTHONNOUSERSITE=1 ros2 run rqt_image_view rqt_image_view
```

撮れる画像の例は `samples/` にある(汀線が写ったもの・沖合の海面)。

---

## 4. 画面を録画する

Gazebo と QGC が動いている様子を動画にする。**録画ターミナルは conda を抜かない**。

```bash
./record_screen.sh laptop demo.mp4 240     # ノート画面を240秒録画して自動停止
./record_screen.sh all demo.mp4            # 画面全体・手動停止(q または Ctrl+C)
```

モニタ構成は実行時に自動検出するので、外部モニタの有無が変わっても動く。
成果例が `demo.mp4`(240秒)。

---

## 5. ファイル構成

> **重要:このプロジェクトは map-drone だけでは動かない。** PX4-Autopilot(シミュレータ
> 本体)など複数の部品が別の場所にインストールされ、通信し合って動く。
> 導入は **[INSTALL.md](INSTALL.md)**、仕組みの解説は **[構成の説明.md](構成の説明.md)** を参照。

```
map-drone/
├── README.md                    ← この文書(全体の入口)
├── INSTALL.md                   ← インストール手順書(新PC・環境が壊れた時はこれ)
├── 構成の説明.md                 ← 部品の役割分担と通信の仕組み(なぜ複数フォルダか)
├── PX4_Drone_Sim_Linux_GPU.md   ← 詳細手順書(環境構築〜応用まで。困ったらこれ)
├── px4_ws/                      ← ROS 2 ワークスペース
│   └── src/
│       ├── okinawa_patrol/      ★ 自作パッケージ(ここだけが書く場所)
│       │   └── okinawa_patrol/
│       │       ├── waypoint_patrol.py  陸上カバレッジ巡回
│       │       ├── sea_patrol.py       海面監視巡回
│       │       └── camera_capture.py   ROS 2 で映像保存
│       ├── px4_msgs/            外部クローン(PX4 のメッセージ定義。編集しない)
│       └── px4_ros_com/         外部クローン(公式サンプル集。編集しない)
├── worlds/                      ← カスタムワールドの原本 + 復元手順
├── capture_camera.py            Gazebo 直結の映像保存(ROS 2 不要)
├── record_screen.sh             画面録画
├── px4_patrol_okinawa.py        MAVSDK 版 巡回(ROS 2 を使わない旧方式・動く)
├── px4_coverage_patrol_okinawa.py  MAVSDK 版 カバレッジ巡回(同上)
├── samples/                     撮影画像の例
├── demo.mp4                     画面録画の成果例
└── _押入れ/                     現役でないもの(mac時代の資料・旧実験画像など)
```

コードを直したら**必ず再ビルド**(`install/` 内のコピーが実行されるため):

```bash
cd ~/work/map-drone/px4_ws && source /opt/ros/humble/setup.bash
colcon build --packages-select okinawa_patrol
```

---

## 6. ハマりどころ(過去に実際に踏んだもの)

| 症状 | 原因と対処 |
|---|---|
| **オフボードに入るのに離陸しない**<br>`Arming denied` / `No connection to the GCS` | QGC 未接続だとアームが拒否される。**QGC を繋ぐ**のが簡単。繋がず自動飛行するなら PX4 起動中に下記パラメータを設定(詳細手順書に記載)<br>`NAV_DLL_ACT=0` / `COM_RCL_EXCEPT=4` / `COM_ARM_WO_GPS=1` |
| **ノードが「ルート生成」で止まる** | PX4 v1.16 以降はトピック名に `_v1` 等が付く。対応済みだが、`ros2 topic list \| grep fmu` で実名を確認する |
| **ビルドが謎のエラーで失敗** | ほぼ Anaconda。`conda deactivate` して `which python3` が `/usr/bin/python3` か確認 |
| **`import cv2` が NumPy エラーで落ちる** | `~/.local` の NumPy 2.x とシステム OpenCV の衝突。実行時に **`PYTHONNOUSERSITE=1`** を付ける |
| **カメラに空しか写らない** | ①離陸前は正常(地面が近すぎて描画されない)②標準ワールドは地面が半透明 → `lawn_opaque` / `henoko_sea` を使う |
| **Gazebo がカクつく** | 起動時に `__NV_PRIME_RENDER_OFFLOAD=1 __GLX_VENDOR_LIBRARY_NAME=nvidia` を付ける(この PC は省電力構成で既定が Intel GPU) |
| **録画が `command not found`** | ffmpeg は Anaconda 側にのみ存在。**録画ターミナルは conda を抜かない**(スクリプトは自動検出するので通常は不要) |
| **録画が CUDA エラー** | GPU エンコード(NVENC)は不調。CPU エンコード(libx264)が既定。そのままで問題ない |
| **PC のファンが回り続ける** | Gazebo サーバ(`gz sim`)が残っていることが多い。`pgrep -a "gz sim"` で確認し PID 指定で `kill` |

---

## 7. 次にやるとしたら

- 撮った映像に**物体検出**(YOLO 等)を掛けて「監視対象を見つけたら記録」まで自動化
  (`camera_capture.py` の `_on_image` に処理を足せばそのまま繋がる。RTX 3060 が活きる)
- 検出結果に応じて**飛行経路を動的に変える**(オフボード制御なので途中変更が可能)
- 深度カメラ / LiDAR 搭載機(`gz_x500_depth` など)で障害物回避へ発展
