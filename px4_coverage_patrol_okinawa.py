#!/usr/bin/env python3
"""
PX4 SITL カバレッジ監視パトロール(沖縄高専 周辺 200m 四方)
=================================================================
問題設定:
  監視半径 20m のドローンで、沖縄高専を中心とした一辺 200m の正方形領域を
  効率よく(隙間なく)監視する飛行ルートを設計し、パトロールを実行する。

設計(芝刈り / boustrophedon パターン):
  - センサ半径 r=20m の機体が直線を飛ぶと、幅 2r=40m の帯を監視できる。
  - よって 40m 間隔の平行線を張り、往復すれば正方形を隙間なく覆える。
  - 縦(南北)方向: 一辺 200m を 40m 間隔 → 5 本の掃引線(中心から ±80, ±40, 0 m)。
    両端の線(±80m)はセンサ半径で ±100m まで届き、外周までカバーする。
  - 各線は東西に全幅(±100m)を往復し、隣の線へは端で横移動(蛇行)。

パラメータを変えれば面積・半径・オーバーラップを自由に調整できる。

前提:
  1) PX4 コンテナが起動していること(Phase 1):
     docker run --rm -it \
       -e PX4_HOME_LAT=26.5246226 -e PX4_HOME_LON=128.0297311 -e PX4_HOME_ALT=50 \
       jonasvautherin/px4-gazebo-headless:latest host.docker.internal
  2) Mac 側に mavsdk が入っていること:  pip3 install mavsdk

実行:
  python3 px4_coverage_patrol_okinawa.py
"""

import asyncio
import math
from mavsdk import System
from mavsdk.mission import MissionItem, MissionPlan

# ==== パラメータ ============================================================
CENTER_LAT = 26.5246226      # 沖縄高専(監視領域の中心)
CENTER_LON = 128.0297311
AREA_SIZE_M = 200.0          # 監視領域(正方形)の一辺 [m]
SENSOR_RADIUS_M = 20.0       # ドローンの監視半径 [m]
OVERLAP = 0.10               # 掃引線どうしの重なり率(0=隙間なしギリギリ, 0.1=10%重ね)
ALTITUDE_M = 50.0            # 監視高度(離陸地点からの相対)[m]
SPEED_MPS = 5.0              # 巡回速度 [m/s]
RETURN_AFTER = True          # 監視後に離陸地点へ自動帰還・着陸

R_EARTH = 6378137.0          # 地球半径 [m](WGS84 近似)


# ==== ルート設計:芝刈りパターン生成 =========================================
def design_coverage_route(side, radius, overlap):
    """(north_m, east_m) の (南北, 東西) オフセット列を返す(蛇行順)。"""
    half = side / 2.0
    spacing = 2.0 * radius * (1.0 - overlap)     # 隣接掃引線の間隔 [m]

    # 掃引線を張るべき南北範囲:両端の線が領域端(±half)までセンサで届くよう ±(half-radius)
    span = 2.0 * (half - radius)
    n_lines = max(1, math.ceil(span / spacing) + 1)

    if n_lines == 1:
        ys = [0.0]
    else:
        step = span / (n_lines - 1)
        ys = [-(half - radius) + i * step for i in range(n_lines)]

    # 各掃引線は東西に全幅(±half)を往復。1本ごとに向きを反転(蛇行)。
    route = []
    for i, y in enumerate(ys):
        if i % 2 == 0:
            xs = [-half, +half]      # 西 → 東
        else:
            xs = [+half, -half]      # 東 → 西
        for x in xs:
            route.append((y, x))     # (north, east)
    return route, ys, spacing


def offset_to_latlon(center_lat, center_lon, north_m, east_m):
    dlat = (north_m / R_EARTH) * (180.0 / math.pi)
    dlon = (east_m / (R_EARTH * math.cos(math.radians(center_lat)))) * (180.0 / math.pi)
    return center_lat + dlat, center_lon + dlon


def route_length(route):
    total = 0.0
    for (y0, x0), (y1, x1) in zip(route, route[1:]):
        total += math.hypot(y1 - y0, x1 - x0)
    return total


def make_mission_item(lat, lon):
    return MissionItem(
        lat, lon, ALTITUDE_M, SPEED_MPS,
        is_fly_through=True,
        gimbal_pitch_deg=float("nan"),
        gimbal_yaw_deg=float("nan"),
        camera_action=MissionItem.CameraAction.NONE,
        loiter_time_s=float("nan"),
        camera_photo_interval_s=float("nan"),
        acceptance_radius_m=float("nan"),
        yaw_deg=float("nan"),
        camera_photo_distance_m=float("nan"),
        vehicle_action=MissionItem.VehicleAction.NONE,
    )


def print_route_summary(route, ys, spacing):
    length = route_length(route)
    print("=" * 56)
    print(" カバレッジ監視ルート設計")
    print("=" * 56)
    print(f"  監視領域       : {AREA_SIZE_M:.0f} m 四方(中心=沖縄高専)")
    print(f"  センサ半径     : {SENSOR_RADIUS_M:.0f} m(監視帯幅 {2*SENSOR_RADIUS_M:.0f} m)")
    print(f"  掃引線の本数   : {len(ys)} 本(間隔 {spacing:.1f} m, 重なり {OVERLAP*100:.0f}%)")
    print(f"  ウェイポイント : {len(route)} 点")
    print(f"  監視高度       : {ALTITUDE_M:.0f} m / 速度 {SPEED_MPS:.1f} m/s")
    print(f"  総飛行距離     : 約 {length:.0f} m(掃引のみ)")
    print(f"  推定所要時間   : 約 {length / SPEED_MPS / 60:.1f} 分")
    print("=" * 56)


# ==== 実行 =================================================================
async def run():
    route, ys, spacing = design_coverage_route(AREA_SIZE_M, SENSOR_RADIUS_M, OVERLAP)
    print_route_summary(route, ys, spacing)

    mission_items = []
    for (north_m, east_m) in route:
        lat, lon = offset_to_latlon(CENTER_LAT, CENTER_LON, north_m, east_m)
        mission_items.append(make_mission_item(lat, lon))

    drone = System()
    print("\nPX4 に接続中 (udp://:14540) ...")
    await drone.connect(system_address="udp://:14540")
    async for state in drone.core.connection_state():
        if state.is_connected:
            print("接続完了")
            break

    print("位置情報(GPS/home)の確立を待機中 ...")
    async for health in drone.telemetry.health():
        if health.is_global_position_ok and health.is_home_position_ok:
            print("位置情報 OK")
            break

    await drone.mission.set_return_to_launch_after_mission(RETURN_AFTER)
    print(f"ミッションをアップロード中(ウェイポイント {len(mission_items)} 点)...")
    await drone.mission.upload_mission(MissionPlan(mission_items))
    print("アップロード完了")

    print_task = asyncio.ensure_future(print_mission_progress(drone))
    running_task = asyncio.ensure_future(observe_is_in_air(drone, print_task))

    print("アーム(モーター始動)...")
    await drone.action.arm()
    print("監視パトロール開始 → 離陸して掃引します")
    await drone.mission.start_mission()

    await running_task
    print("監視完了・着陸しました。終了します。")


async def print_mission_progress(drone):
    async for progress in drone.mission.mission_progress():
        print(f"  進捗: {progress.current} / {progress.total}")


async def observe_is_in_air(drone, print_task):
    was_in_air = False
    async for is_in_air in drone.telemetry.in_air():
        if is_in_air:
            was_in_air = True
        if was_in_air and not is_in_air:
            await asyncio.sleep(2)
            print_task.cancel()
            try:
                await print_task
            except asyncio.CancelledError:
                pass
            return


if __name__ == "__main__":
    asyncio.run(run())
