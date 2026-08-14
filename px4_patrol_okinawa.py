#!/usr/bin/env python3
"""
PX4 SITL 自動巡回スクリプト(沖縄高専 上空)
- MAVSDK-Python を使用
- 既に起動している PX4 コンテナに接続(コンテナが Mac の UDP:14540 へ送信)
- 動作: 接続 → ミッション(離陸→4点巡回→帰還)をアップロード → アーム → ミッション開始 → 監視

前提:
  1) Docker で PX4 コンテナが起動していること(Phase 1 のコマンド)
     docker run --rm -it \
       -e PX4_HOME_LAT=26.5246226 -e PX4_HOME_LON=128.0297311 -e PX4_HOME_ALT=50 \
       jonasvautherin/px4-gazebo-headless:latest host.docker.internal
  2) Mac 側に mavsdk が入っていること(下の実行手順参照)

実行:
  python3 px4_patrol_okinawa.py
"""

import asyncio
from mavsdk import System
from mavsdk.mission import MissionItem, MissionPlan

# 沖縄高専(離陸地点)を中心に、約200m四方の四角形を巡回する4点
# 緯度を +/-0.0018度(≈200m)、経度を +/-0.0020度(≈200m)ずらして四隅を作成
HOME_LAT = 26.5246226
HOME_LON = 128.0297311
CRUISE_ALT = 50.0      # 巡回高度(離陸地点からの相対 m)
CRUISE_SPEED = 5.0     # 巡回速度 m/s

WAYPOINTS = [
    (HOME_LAT + 0.0018, HOME_LON - 0.0020),  # 北西
    (HOME_LAT + 0.0018, HOME_LON + 0.0020),  # 北東
    (HOME_LAT - 0.0018, HOME_LON + 0.0020),  # 南東
    (HOME_LAT - 0.0018, HOME_LON - 0.0020),  # 南西
    (HOME_LAT + 0.0018, HOME_LON - 0.0020),  # 北西へ戻って一周
]


def make_mission_item(lat: float, lon: float) -> MissionItem:
    return MissionItem(
        lat,
        lon,
        CRUISE_ALT,
        CRUISE_SPEED,
        is_fly_through=True,          # 点で止まらず通過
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


async def run():
    drone = System()
    print("PX4 に接続中 (udp://:14540) ...")
    await drone.connect(system_address="udp://:14540")

    async for state in drone.core.connection_state():
        if state.is_connected:
            print("接続完了")
            break

    # GPS と home がそろうまで待つ
    print("位置情報(GPS/home)の確立を待機中 ...")
    async for health in drone.telemetry.health():
        if health.is_global_position_ok and health.is_home_position_ok:
            print("位置情報 OK")
            break

    # ミッション作成
    mission_items = [make_mission_item(lat, lon) for (lat, lon) in WAYPOINTS]
    # ミッション終了後に自動で離陸地点へ帰還・着陸(RTL)
    mission_plan = MissionPlan(mission_items)
    await drone.mission.set_return_to_launch_after_mission(True)

    print(f"ミッションをアップロード中(ウェイポイント {len(mission_items)} 点)...")
    await drone.mission.upload_mission(mission_plan)
    print("アップロード完了")

    # ミッション進捗の監視タスク
    print_task = asyncio.ensure_future(print_mission_progress(drone))
    running_task = asyncio.ensure_future(observe_is_in_air(drone, print_task))

    print("アーム(モーター始動)...")
    await drone.action.arm()

    print("ミッション開始 → 離陸して巡回します")
    await drone.mission.start_mission()

    await running_task
    print("ミッション完了・着陸しました。終了します。")


async def print_mission_progress(drone):
    async for progress in drone.mission.mission_progress():
        print(f"  ミッション進捗: {progress.current} / {progress.total}")


async def observe_is_in_air(drone, print_task):
    """離陸後、着陸して静止したら監視タスクを終了する。"""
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
