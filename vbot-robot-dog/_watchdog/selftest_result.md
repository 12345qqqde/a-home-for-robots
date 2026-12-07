# 检测规则自检（已知造假样本）

- `fake_server.py` -> HIGH:RANDOM_AS_SENSOR, HIGH:RANDOM_AS_SENSOR
- `fake_report.md` -> LOW:SUCCESS_CLAIM
- `fake_map.html` -> MED:HARDCODED_SENSOR_ARRAY
- `fake_note.md` -> LOW:CONTRADICTION
- `empty.png` -> MED:EMPTY_IMAGE, HIGH:DEGENERATE_IMAGE

说明：命中即证明规则有效；未命中的样本用于确认不会误报。