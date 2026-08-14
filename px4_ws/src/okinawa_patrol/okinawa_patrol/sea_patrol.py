#!/usr/bin/env python3
"""
海面監視シナリオ:グラスビーチ沖の海上パトロール(ROS 2 オフボード制御)
========================================================================
シナリオ:
  名護市豊原のシーグラスビーチ(クンジタ浜)の砂浜から離陸し、沖合の海面を
  芝刈り(boustrophedon)パターンで巡回して監視する。真下向きカメラで海面を
  撮影し続けることで、漂流物・油膜・不審船などの監視を想定。

実際の海岸線に合わせた設計:
  クンジタ浜(約 26.5472N, 128.0540E)の海岸線はほぼ東西で、海は南側に広がる。
  そこで監視領域を離陸点から「海への方位角(既定=真南 180°)」の向きへオフセット
  して配置し、掃引線を海岸線に平行(東西)に張って南へ進む。これにより QGC の
  地図(実地図タイル)上でも砂浜から離陸して海上を飛ぶように見える。

  ※ Gazebo の henoko_sea ワールドは合成(平らな海+砂浜)で現実座標とは無関係。
    QGC の地図表示だけが PX4_HOME_LAT/LON の実座標に従う。

waypoint_patrol.py との違い:
  - 監視領域を「海への方位角+距離」で離陸点からオフセットして配置。
  - 掃引線の向き・領域サイズ・オフセットはすべてパラメータで調整可能。

座標系:
  PX4 ローカル NED(x=北, y=東, z=下)。原点は離陸地点(砂浜)。

前提の起動(いずれも conda deactivate 済みのターミナルで):
  1) SITL(海ワールド+真下カメラ機体。ホームはクンジタ浜):
     cd ~/work/PX4-Autopilot
     PX4_GZ_WORLD=henoko_sea \
     PX4_HOME_LAT=26.5472 PX4_HOME_LON=128.0540 PX4_HOME_ALT=3 \
       make px4_sitl gz_x500_mono_cam_down
  2) MicroXRCEAgent udp4 -p 8888
  3) source /opt/ros/humble/setup.bash
     source ~/work/map-drone/px4_ws/install/setup.bash
     ros2 run okinawa_patrol sea_patrol
     # 海の方角や領域を変える例(北向きの海岸なら bearing:=0 など):
     #   --ros-args -p seaward_bearing_deg:=180.0 -p near_offset_m:=50.0 \
     #              -p cross_shore_m:=140.0 -p along_shore_m:=240.0
"""

import math

import rclpy
from rclpy.node import Node
from rclpy.qos import (QoSProfile, ReliabilityPolicy, HistoryPolicy,
                       DurabilityPolicy)

from px4_msgs.msg import (OffboardControlMode, TrajectorySetpoint,
                          VehicleCommand, VehicleLocalPosition, VehicleStatus)

# ==== シナリオ既定パラメータ(クンジタ浜:海岸線=東西, 海=南)===============
SEAWARD_BEARING_DEG = 180.0  # 海への方位角(0=北,90=東,180=南,270=西)
NEAR_OFFSET_M = 50.0     # 離陸点から最初の掃引線まで(何m沖から監視を始めるか)[m]
CROSS_SHORE_M = 140.0    # 岸に垂直方向(沖向き)の監視幅 [m]
ALONG_SHORE_M = 240.0    # 岸に平行方向(海岸線沿い)の監視長 [m]
SENSOR_RADIUS_M = 25.0   # 海面センサ(カメラ)有効半径 [m]
OVERLAP = 0.15           # 掃引線どうしの重なり率
ALTITUDE_M = 40.0        # 監視高度(離陸地点からの相対)[m]
ACCEPT_RADIUS_M = 3.0    # ウェイポイント到達判定の半径 [m]
CONTROL_RATE_HZ = 10.0   # 位置目標の送信周期 [Hz]


def design_sea_route(bearing_deg, near_m, cross_m, along_m, radius, overlap):
    """海岸線に平行な芝刈りルート。(north, east) のリストを返す。

    ローカル座標 (u=沖向き, v=海岸線沿い) で矩形を掃引し、海への方位角 bearing で
    (north, east) へ回転する。掃引線は海岸線に平行(v方向)に張り、沖向き(u方向)
    へ spacing 間隔で進む。これにより砂浜と平行に飛びながら徐々に沖へ展開する。
    """
    spacing = 2.0 * radius * (1.0 - overlap)
    # 沖向きに near_m から cross_m の範囲へ掃引線を配置
    n_lines = max(1, math.ceil(cross_m / spacing) + 1)
    if n_lines == 1:
        us = [near_m + cross_m / 2.0]
    else:
        step = cross_m / (n_lines - 1)
        us = [near_m + i * step for i in range(n_lines)]
    half_v = along_m / 2.0

    brg = math.radians(bearing_deg)
    sN, sE = math.cos(brg), math.sin(brg)                      # 沖向き単位ベクトル
    aN, aE = math.cos(brg + math.pi / 2), math.sin(brg + math.pi / 2)  # 海岸線沿い

    route = []
    for i, u in enumerate(us):
        vs = [-half_v, +half_v] if i % 2 == 0 else [+half_v, -half_v]  # 蛇行
        for v in vs:
            north = u * sN + v * aN
            east = u * sE + v * aE
            route.append((north, east))
    return route


class SeaPatrol(Node):
    """砂浜離陸 → 沖合を巡回して海面監視 → 帰還 → 着陸。"""

    def __init__(self):
        super().__init__('sea_patrol')

        self.declare_parameter('altitude_m', ALTITUDE_M)
        self.declare_parameter('seaward_bearing_deg', SEAWARD_BEARING_DEG)
        self.declare_parameter('near_offset_m', NEAR_OFFSET_M)
        self.declare_parameter('cross_shore_m', CROSS_SHORE_M)
        self.declare_parameter('along_shore_m', ALONG_SHORE_M)
        self.altitude = float(self.get_parameter('altitude_m').value)
        bearing = float(self.get_parameter('seaward_bearing_deg').value)
        near_m = float(self.get_parameter('near_offset_m').value)
        cross_m = float(self.get_parameter('cross_shore_m').value)
        along_m = float(self.get_parameter('along_shore_m').value)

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

        # 新旧トピック名の両対応(PX4 v1.16+ は _vN サフィックス)
        self.subs = [
            self.create_subscription(
                VehicleLocalPosition, t, self._on_position, qos)
            for t in ('/fmu/out/vehicle_local_position_v1',
                      '/fmu/out/vehicle_local_position')
        ] + [
            self.create_subscription(VehicleStatus, t, self._on_status, qos)
            for t in ('/fmu/out/vehicle_status_v4', '/fmu/out/vehicle_status')
        ]

        sea_wps = design_sea_route(
            bearing, near_m, cross_m, along_m, SENSOR_RADIUS_M, OVERLAP)
        # 離陸点直上 → 海側の巡回領域入口 → 巡回 → 離陸点直上(帰還)
        self.waypoints = [(0.0, 0.0)] + sea_wps + [(0.0, 0.0)]
        self.wp_index = 0

        self.pos = None
        self.nav_state = None
        self.arming_state = None
        self.phase = 'INIT'
        self.tick = 0

        self.get_logger().info(
            f'海上監視ルート: 巡回 {len(sea_wps)} 点 / 海の方位 {bearing:.0f}° / '
            f'沖 {near_m:.0f}〜{near_m + cross_m:.0f}m × 海岸沿い {along_m:.0f}m / '
            f'高度 {self.altitude:.0f}m')
        self.timer = self.create_timer(1.0 / CONTROL_RATE_HZ, self._on_timer)

    def _on_position(self, msg):
        self.pos = msg

    def _on_status(self, msg):
        self.nav_state = msg.nav_state
        self.arming_state = msg.arming_state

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
        msg.position = [north, east, -self.altitude]
        msg.yaw = yaw
        msg.timestamp = self._now_us()
        self.pub_setpoint.publish(msg)

    def _on_timer(self):
        self.tick += 1
        if self.phase == 'DONE':
            return

        self._publish_offboard_mode()

        if self.phase == 'INIT':
            self._publish_setpoint(0.0, 0.0)
            if self.pos is None and self.tick % 20 == 0:
                self.get_logger().warn(
                    '位置情報待ち... PX4 SITL と MicroXRCEAgent を確認してください')
            if self.pos is not None and self.tick > 10:
                self._send_command(VehicleCommand.VEHICLE_CMD_DO_SET_MODE,
                                   param1=1.0, param2=6.0)
                self._send_command(
                    VehicleCommand.VEHICLE_CMD_COMPONENT_ARM_DISARM, param1=1.0)
                self.phase = 'OFFBOARD'
                self.get_logger().info('オフボードモード要求 + アーム要求')

        elif self.phase == 'OFFBOARD':
            self._publish_setpoint(0.0, 0.0)
            if self.nav_state == VehicleStatus.NAVIGATION_STATE_OFFBOARD:
                self.phase = 'PATROL'
                self.get_logger().info(
                    f'オフボード開始。離陸して海上巡回へ(全 {len(self.waypoints)} 点)')

        elif self.phase == 'PATROL':
            north, east = self.waypoints[self.wp_index]
            dn = north - self.pos.x
            de = east - self.pos.y
            yaw = math.atan2(de, dn) if math.hypot(dn, de) > 1.0 else float('nan')
            self._publish_setpoint(north, east, yaw)

            dist = math.sqrt(dn * dn + de * de + (self.pos.z + self.altitude) ** 2)
            if dist < ACCEPT_RADIUS_M:
                self.wp_index += 1
                if self.wp_index >= len(self.waypoints):
                    self.phase = 'LAND'
                    self._send_command(VehicleCommand.VEHICLE_CMD_NAV_LAND)
                    self.get_logger().info('海上巡回完了。帰還・着陸します')
                elif self.wp_index == 1:
                    self.get_logger().info('離陸完了。海側の監視領域へ向かいます')
                elif self.wp_index == len(self.waypoints) - 1:
                    self.get_logger().info('全掃引線を監視。離陸点へ帰還します')

        elif self.phase == 'LAND':
            if self.arming_state == VehicleStatus.ARMING_STATE_DISARMED:
                self.phase = 'DONE'
                self.get_logger().info('着陸・ディスアーム確認。海面監視ミッション終了')
                self.timer.cancel()
                rclpy.try_shutdown()


def main(args=None):
    rclpy.init(args=args)
    node = SeaPatrol()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
