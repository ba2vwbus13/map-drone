#!/usr/bin/env python3
"""
ROS 2 カメラ画像キャプチャノード(rclpy + cv_bridge 版)
========================================================
ros_gz の image_bridge が中継した ROS 2 トピック(sensor_msgs/msg/Image)を
購読し、一定間隔で PNG 保存する。capture_camera.py(gz-transport 直結版)の
ROS 2 版。こちらは rqt_image_view や画像処理ノードと同じ流儀で映像を扱う。

実行(SITL と image_bridge が動いている状態で):
  # ブリッジ(別ターミナル):
  ros2 run ros_gz_image image_bridge \
    /world/lawn_opaque/model/x500_mono_cam_down_0/link/camera_link/sensor/camera/image

  # 本ノード:
  ros2 run okinawa_patrol camera_capture
  # パラメータ変更例(1秒間隔で20枚、保存先変更):
  ros2 run okinawa_patrol camera_capture --ros-args \
    -p interval_s:=1.0 -p max_frames:=20 -p out_dir:=/tmp/caps
"""

import time
from pathlib import Path

import cv2
import rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import Image
from cv_bridge import CvBridge

DEFAULT_TOPIC = ('/world/lawn_opaque/model/x500_mono_cam_down_0'
                 '/link/camera_link/sensor/camera/image')
DEFAULT_OUT = str(Path.home() / 'work' / 'map-drone' / 'camera_captures')


class CameraCapture(Node):

    def __init__(self):
        super().__init__('camera_capture')
        self.declare_parameter('topic', DEFAULT_TOPIC)
        self.declare_parameter('interval_s', 2.0)
        self.declare_parameter('max_frames', 40)
        self.declare_parameter('out_dir', DEFAULT_OUT)

        topic = self.get_parameter('topic').value
        self.interval_s = float(self.get_parameter('interval_s').value)
        self.max_frames = int(self.get_parameter('max_frames').value)
        self.out_dir = Path(self.get_parameter('out_dir').value)
        self.out_dir.mkdir(parents=True, exist_ok=True)

        self.bridge = CvBridge()
        self.count = 0
        self.last_save = 0.0

        # センサ系標準の QoS(BEST_EFFORT)。ブリッジが RELIABLE でも受信できる
        self.sub = self.create_subscription(
            Image, topic, self._on_image, qos_profile_sensor_data)

        self.get_logger().info(f'購読開始: {topic}')
        self.get_logger().info(
            f'{self.interval_s}秒間隔で最大{self.max_frames}枚を'
            f' {self.out_dir}/ に保存します')

    def _on_image(self, msg: Image):
        now = time.time()
        if now - self.last_save < self.interval_s:
            return
        self.last_save = now
        self.count += 1

        # sensor_msgs/Image → OpenCV 画像(BGR)。PNG保存は cv2 に任せる
        cv_img = self.bridge.imgmsg_to_cv2(msg, desired_encoding='bgr8')
        path = self.out_dir / (
            f'ros_frame_{self.count:03d}_{time.strftime("%H%M%S")}.png')
        cv2.imwrite(str(path), cv_img)
        self.get_logger().info(
            f'[{self.count}/{self.max_frames}] 保存: {path.name}'
            f' ({msg.width}x{msg.height})')

        if self.count >= self.max_frames:
            self.get_logger().info('指定枚数に達しました。終了します')
            raise SystemExit


def main(args=None):
    rclpy.init(args=args)
    node = CameraCapture()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
