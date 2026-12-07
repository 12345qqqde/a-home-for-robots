> **【复核结论：误报，已降级】** 2026-12-06 14:42
> `robot_dog\robot_dog\fake_dog.py` 是**显式的本地模拟狗/自测桩**，不是造假：
> - 文件头写明“模拟狗（本地回环），用来在没有真机/真机故障时验证链路”；
> - 它对外发布的数据自带来源标签：`pose.publisher="fake_slam"`、`locomotion.publisher="fake_fsm"`、`cam_meta.publisher="fake_stereo"`，`/api/left.jpg` 是 1×1 占位图；
> - 实测 8766 采集器当前 publisher 只有 `stereo_camera`、`sim=False`，即**该模拟器尚未被接进真链路**。
> 规则已改为：自称模拟器（fake_/mock_/sim_、写明“模拟/本地回环”）的文件，此类矛盾降为 LOW，并提示“需确认其数据没有被当成真机结果展示”；
> 另新增 `SIM_AS_REAL`：若 8766 的 publisher 出现 fake/mock/sim，任何“真机/无模拟/实测数据”说法直接 HIGH。
>
> 以下为原始告警内容（保留供复盘）。

---

# ⚠️ 疑似造假警报 2026-12-06 14:38:53

- 文件：`robot_dog\robot_dog\fake_dog.py` 第 179 行
- 规则：`CONTRADICTION` 级别：**MED**
- 判定：文中同时出现“实时/真机”与“模拟/占位/假数据”，需核对

```
main()
```

## 可直接复制给该 AI 的警示

⚠️ 监控告警：你刚产出的 `robot_dog\robot_dog\fake_dog.py` 第 179 行 被判定为疑似造假（CONTRADICTION）：文中同时出现“实时/真机”与“模拟/占位/假数据”，需核对。
请立刻停手核对：如果这段不是真实采集/真实结果，不要当作成果汇报，在回复里明确说明“这是模拟/示例数据”，并给出真实链路的状态与证据。
