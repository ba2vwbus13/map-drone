#!/usr/bin/env python3
"""
Gazebo カメラ画像キャプチャ
============================
x500_mono_cam_down(真下向きカメラ機体)の映像を Gazebo トピックから購読し、
一定間隔で PNG 保存する。ROS 2 を経由しない最小構成(gz-transport 直結)。

実行(システム Python で。conda は抜くこと):
  PYTHONNOUSERSITE=1 python3 capture_camera.py [保存間隔秒] [最大枚数]

注意: PYTHONNOUSERSITE=1 は ~/.local の新しい protobuf が
      gz バインディングと衝突するのを避けるため必須。
"""

import os
import sys
import time
import threading
from pathlib import Path

from PIL import Image as PILImage
from gz.transport13 import Node
from gz.msgs10.image_pb2 import Image

# ワールド名やモデル名を変えた場合は環境変数 CAMERA_TOPIC で上書きできる
TOPIC = os.environ.get(
    'CAMERA_TOPIC',
    '/world/lawn_opaque/model/x500_mono_cam_down_0/link/camera_link/sensor/camera/image')
OUT_DIR = Path(__file__).parent / 'camera_captures'

interval_s = float(sys.argv[1]) if len(sys.argv) > 1 else 2.0
max_frames = int(sys.argv[2]) if len(sys.argv) > 2 else 60

OUT_DIR.mkdir(exist_ok=True)
lock = threading.Lock()
state = {'last_save': 0.0, 'count': 0}


def on_image(msg: Image):
    with lock:
        now = time.time()
        if now - state['last_save'] < interval_s or state['count'] >= max_frames:
            return
        state['last_save'] = now
        state['count'] += 1
        n = state['count']
    img = PILImage.frombytes('RGB', (msg.width, msg.height), msg.data)
    path = OUT_DIR / f'frame_{n:03d}_{time.strftime("%H%M%S")}.png'
    img.save(path)
    print(f'[{n}/{max_frames}] 保存: {path.name} ({msg.width}x{msg.height})',
          flush=True)


def main():
    node = Node()
    if not node.subscribe(Image, TOPIC, on_image):
        print(f'購読失敗: {TOPIC}', file=sys.stderr)
        print('gz topic -l | grep image でトピック名を確認してください',
              file=sys.stderr)
        sys.exit(1)
    print(f'カメラ購読開始: {TOPIC}')
    print(f'{interval_s}秒間隔で最大{max_frames}枚を {OUT_DIR}/ に保存します')
    try:
        while state['count'] < max_frames:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    print(f'終了: {state["count"]} 枚保存しました')


if __name__ == '__main__':
    main()
