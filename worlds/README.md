# カスタムワールド(このプロジェクトの成果物)

PX4 標準ワールドは地面が半透明で、真下向きカメラだと地面が描画されない。
その対策として作った不透明ワールド2種。**PX4-Autopilot は git clone した外部
リポジトリなので、再 clone や `git clean` で消える。ここが原本。**

| ファイル | 内容 |
|---|---|
| `lawn_opaque.sdf` | 芝生(不透明)。陸上巡回 `waypoint_patrol` 用 |
| `henoko_sea.sdf` | 海面(不透明・青)+ 北側に砂浜の帯。海上巡回 `sea_patrol` 用 |

## PX4 側へ配置(消えていたら実行)

```bash
cp ~/work/map-drone/worlds/*.sdf ~/work/PX4-Autopilot/Tools/simulation/gz/worlds/
```

起動時は `PX4_GZ_WORLD=henoko_sea` のようにワールド名(拡張子なし)で指定する。
