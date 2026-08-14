#!/usr/bin/env python3
"""
ROS 2 オフボード制御によるウェイポイント巡回ノード
====================================================
MAVSDK 版(px4_coverage_patrol_okinawa.py)と同じ芝刈りカバレッジルートを、
ROS 2 + uXRCE-DDS のオフボード制御で飛行する。

MAVSDK 版との違い:
  - ミッションを機体にアップロードするのではなく、このノードが 10Hz で
    位置目標(TrajectorySetpoint)を送り続けて機体を誘導する。
  - 到達判定・次のウェイポイントへの切り替えはノード側で行うため、
    飛行中に経路を動的に変更する制御へ発展させやすい。

座標系:
  PX4 のローカル座標(NED: x=北, y=東, z=下)。原点は機体の起動地点
  (= PX4_HOME で指定した沖縄高専)なので、ルート設計の (north, east)
  オフセット [m] をそのまま位置目標として使える。GPS 座標変換は不要。

実行(3ターミナル、いずれも conda deactivate してから):
  1) cd ~/work/PX4-Autopilot && PX4_HOME_LAT=26.5246226 PX4_HOME_LON=128.0297311 \
     PX4_HOME_ALT=50 make px4_sitl gz_x500
  2) MicroXRCEAgent udp4 -p 8888
  3) source /opt/ros/humble/setup.bash && source ~/work/map-drone/px4_ws/install/setup.bash
     ros2 run okinawa_patrol waypoint_patrol
"""

import math

import rclpy
from rclpy.node import Node
from rclpy.qos import (QoSProfile, ReliabilityPolicy, HistoryPolicy,
                       DurabilityPolicy)

from px4_msgs.msg import (OffboardControlMode, TrajectorySetpoint,
                          VehicleCommand, VehicleLocalPosition, VehicleStatus)

# ==== パラメータ(MAVSDK 版と同じ)==========================================
AREA_SIZE_M = 200.0      # 監視領域(正方形)の一辺 [m]
SENSOR_RADIUS_M = 20.0   # ドローンの監視半径 [m]
OVERLAP = 0.10           # 掃引線どうしの重なり率
ALTITUDE_M = 50.0        # 監視高度(離陸地点からの相対)[m]
ACCEPT_RADIUS_M = 2.0    # ウェイポイント到達判定の半径 [m]
CONTROL_RATE_HZ = 10.0   # 位置目標の送信周期(オフボードは 2Hz 以上必須)


def design_coverage_route(side, radius, overlap):
    """芝刈り(boustrophedon)ルート。(north_m, east_m) のリストを返す。"""
    half = side / 2.0
    spacing = 2.0 * radius * (1.0 - overlap)
    span = 2.0 * (half - radius)
    n_lines = max(1, math.ceil(span / spacing) + 1)

    if n_lines == 1:
        ys = [0.0]
    else:
        step = span / (n_lines - 1)
        ys = [-(half - radius) + i * step for i in range(n_lines)]

    route = []
    for i, y in enumerate(ys):
        xs = [-half, +half] if i % 2 == 0 else [+half, -half]
        for x in xs:
            route.append((y, x))          # (north, east)
    return route


class WaypointPatrol(Node):
    """離陸 → カバレッジ巡回 → 帰還 → 着陸 を行うオフボード制御ノード。"""

    def __init__(self):
        super().__init__('waypoint_patrol')

        # PX4 の uXRCE-DDS トピックは BEST_EFFORT。合わせないと受信できない。
        qos = QoSProfile(
            reliability=ReliabilityPolicy.BEST_EFFORT,
            durability=DurabilityPolicy.TRANSIENT_LOCAL,
            history=HistoryPolicy.KEEP_LAST,
            depth=1,
        )

        self.pub_offboard = self.create_publisher(
            OffboardControlMode, '/fmu/in/offboard_control_mode', qos)
        self.pub_setpoint = self.create_publisher(
            TrajectorySetpoint, '/fmu/in/trajectory_setpoint', qos)
        self.pub_command = self.create_publisher(
            VehicleCommand, '/fmu/in/vehicle_command', qos)

        # PX4 v1.16 以降はメッセージバージョニングでトピック名に _vN が付く
        # (例: vehicle_local_position_v1)。旧 PX4 はサフィックスなし。
        # どちらでも動くよう両方を購読する(存在しない側は何も流れないだけ)。
        self.subs = [
            self.create_subscription(
                VehicleLocalPosition, topic, self._on_position, qos)
            for topic in ('/fmu/out/vehicle_local_position_v1',
                          '/fmu/out/vehicle_local_position')
        ] + [
            self.create_subscription(
                VehicleStatus, topic, self._on_status, qos)
            for topic in ('/fmu/out/vehicle_status_v4',
                          '/fmu/out/vehicle_status')
        ]

        # ルート: 離陸点直上 → 巡回 → 離陸点直上(帰還)
        wps = design_coverage_route(AREA_SIZE_M, SENSOR_RADIUS_M, OVERLAP)
        self.waypoints = [(0.0, 0.0)] + wps + [(0.0, 0.0)]
        self.wp_index = 0

        self.pos = None              # VehicleLocalPosition
        self.nav_state = None
        self.arming_state = None
        self.phase = 'INIT'          # INIT → OFFBOARD → PATROL → LAND → DONE
        self.tick = 0

        self.get_logger().info(
            f'ルート生成: 巡回 {len(wps)} 点 + 帰還(高度 {ALTITUDE_M}m)')
        self.timer = self.create_timer(1.0 / CONTROL_RATE_HZ, self._on_timer)

    # ---- コールバック -------------------------------------------------
    def _on_position(self, msg):
        self.pos = msg

    def _on_status(self, msg):
        self.nav_state = msg.nav_state
        self.arming_state = msg.arming_state

    # ---- PX4 へのメッセージ送信 ---------------------------------------
    def _now_us(self):
        return int(self.get_clock().now().nanoseconds / 1000)

    def _send_command(self, command, param1=0.0, param2=0.0):
        msg = VehicleCommand()
        msg.command = command
        msg.param1 = param1
        msg.param2 = param2
        msg.target_system = 1
        msg.target_component = 1
        msg.source_system = 1
        msg.source_component = 1
        msg.from_external = True
        msg.timestamp = self._now_us()
        self.pub_command.publish(msg)

    def _publish_offboard_mode(self):
        msg = OffboardControlMode()
        msg.position = True
        msg.timestamp = self._now_us()
        self.pub_offboard.publish(msg)

    def _publish_setpoint(self, north, east, yaw=float('nan')):
        msg = TrajectorySetpoint()
        msg.position = [north, east, -ALTITUDE_M]   # NED: 上空は z が負
        msg.yaw = yaw
        msg.timestamp = self._now_us()
        self.pub_setpoint.publish(msg)

    # ---- メインループ(10Hz)------------------------------------------
    def _on_timer(self):
        self.tick += 1
        if self.phase == 'DONE':
            return

        # オフボード維持には OffboardControlMode を常に流し続ける必要がある
        self._publish_offboard_mode()

        if self.phase == 'INIT':
            # 位置情報を受信できるまで待ち、目標を流し始めてからモード遷移
            self._publish_setpoint(0.0, 0.0)
            if self.pos is None and self.tick % 20 == 0:
                self.get_logger().warn(
                    '位置情報(/fmu/out/vehicle_local_position*)待ち... '
                    'PX4 SITL と MicroXRCEAgent の起動を確認してください')
            if self.pos is not None and self.tick > 10:
                self._send_command(VehicleCommand.VEHICLE_CMD_DO_SET_MODE,
                                   param1=1.0, param2=6.0)   # 6 = OFFBOARD
                self._send_command(
                    VehicleCommand.VEHICLE_CMD_COMPONENT_ARM_DISARM,
                    param1=1.0)                               # アーム
                self.phase = 'OFFBOARD'
                self.get_logger().info('オフボードモード要求 + アーム要求')

        elif self.phase == 'OFFBOARD':
            self._publish_setpoint(0.0, 0.0)
            if self.nav_state == VehicleStatus.NAVIGATION_STATE_OFFBOARD:
                self.phase = 'PATROL'
                self.get_logger().info(
                    f'オフボード開始。離陸して WP1/{len(self.waypoints)} へ')

        elif self.phase == 'PATROL':
            north, east = self.waypoints[self.wp_index]

            # 進行方向に機首を向ける(監視カメラを前に向ける想定)
            dn = north - self.pos.x
            de = east - self.pos.y
            yaw = math.atan2(de, dn) if math.hypot(dn, de) > 1.0 else float('nan')
            self._publish_setpoint(north, east, yaw)

            dist = math.sqrt(dn * dn + de * de + (self.pos.z + ALTITUDE_M) ** 2)
            if dist < ACCEPT_RADIUS_M:
                self.wp_index += 1
                if self.wp_index >= len(self.waypoints):
                    self.phase = 'LAND'
                    self._send_command(VehicleCommand.VEHICLE_CMD_NAV_LAND)
                    self.get_logger().info('巡回完了。着陸します')
                else:
                    self.get_logger().info(
                        f'WP{self.wp_index}/{len(self.waypoints)} 到達 → 次へ')

        elif self.phase == 'LAND':
            # NAV_LAND 後は PX4 が着陸を管理。接地後の自動ディスアームを待つ
            if self.arming_state == VehicleStatus.ARMING_STATE_DISARMED:
                self.phase = 'DONE'
                self.get_logger().info('着陸・ディスアーム確認。巡回ミッション終了')
                self.timer.cancel()
                rclpy.try_shutdown()   # spin を抜けてノードを終了させる


def main(args=None):
    rclpy.init(args=args)
    node = WaypointPatrol()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
