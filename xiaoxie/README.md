# 小蝎 · 电子皮肤交互机器人

[English](README.en.md) | **中文**

> 本目录是团队仓库 `a-home-for-robots` 的子项目（上位机 + 电脑端软件），
> 与 `xgoduck/` 平级，可独立部署。

一只会看你脸色的小机器人：**摸它会开心、拍它会生气、跟它说话它会回答，还会动身体。**

硬件是 RDK X5 + 一块自制的 32×32 电子皮肤 + 一块小屏 + 一个 I2S 音频模块 + 飞特串行舵机。
软件全部是 Python，跑在 X5（感知与显示）和一台电脑（语音识别、大模型、语音合成）上。

> 这个仓库里只有软件。电子皮肤的固件、机械结构（3D 打印件）不在本仓库；
> **电子皮肤的 USB 通信协议属于厂家商业机密，同样不提供**——接入方法见 4.1 节与 `x5/skin_source.py`。

## 实测环境

| 项 | 实测型号 / 版本 |
|---|---|
| 上位机 | **D-Robotics RDK X5 V1.0**（`cat /proc/device-tree/model`） |
| 系统 | RDK OS **3.5.0**，内核 `6.1.83` |
| X5 Python | 3.10.12 |
| X5 依赖 | `numpy 1.26.4`、`Pillow 11.3.0`、`sherpa-onnx 2.0.3`、`pyusb 1.3.1` |
| 电脑端 | Windows 10/11 + Python 3.10.11（`numpy 2.2.6`、`requests 2.33.1`、`edge-tts 7.4.2`） |
| 小屏 | ILI9341 320×240，SPI1（CS = 24 号针 = `spidev1.1`） |
| 音频模块 | I2S1 数字麦克风 + 功放，MCLK 需 3.072 MHz（见第 7 节） |
| 舵机 | 飞特 STS3215-12V，UART1，1000000 bps，默认 6 个串联（ID 1～6） |
| 电子皮肤 | 厂家 32×32 压力阵列 + 5 通道电容，USB（协议不公开） |

---

## 1. 它能做什么

| 功能 | 说明 |
|---|---|
| **手势识别** | 抚摸 / 拍打 / 按压，SVM 分类，约 70 帧/秒，跨人可用 |
| **动态表情** | 320×240 小屏上的红球脸，带过渡动画、眨眼、说话嘴型；三档好感度表情不同 |
| **好感度** | 0–100，抚摸 +4、拍打 −8、按压不变；掉电保存；跨档会换表情并说不同的话 |
| **语音对话** | 喊“小蝎小蝎” → 回“在呢” → 录下问题 → 转文字 → 大模型回答 → 说出来；答完 8 秒内可直接追问，不用再喊 |
| **控制身体** | 大模型通过 function calling 决定点头、摆动、松力；6 个舵机串联同步动作，个数可在配置里改 |
| **HDMI 面板** | 接显示器可看压力热图、能量曲线、识别记录、好感度（独立进程，不拖慢识别） |

---

## 2. 系统架构

```
                    ┌──────────────── RDK X5 ────────────────┐
  电子皮肤 ══USB══> │ x5-eyes  手势识别 + 表情 + 小屏 + 面板  │
                    │            │                           │
                    │            └──触摸→ 9100 说一句         │
  小屏 ══SPI1══>    │ x5-tts   唤醒词 + 播报 + 录音          │
  音频模块 ══I2S1══>│            ↕ 9102 说话嘴型              │
  舵机 ══UART1══>   │ x5-body  舵机服务 (9101)                │
                    └───────────────┬────────────────────────┘
                                    │ 局域网
                    ┌───────────────┴───── 电脑 ─────────────┐
                    │ voice_chat (9300)                      │
                    │   录音 → ASR 转文字 → 大模型 → 回答文字 │
                    │ tts_relay  (9200)                      │
                    │   文字 → 语音 (晓伊 / 本地 VITS / 百度) │
                    └────────────────────────────────────────┘
```

**为什么语音要放电脑上？** X5 的算力要留给视觉和实时识别，而语音识别 + 大模型在电脑上跑只要几百毫秒。X5 只负责听、录、播，其余交给电脑。X5 也能自己联网合成语音，但没有这个必要。

### 端口一览

| 端口 | 在哪 | 作用 |
|---|---|---|
| 9100 | X5 | 收一段文字 → 说出来（TCP/UDP） |
| 9101 | X5 | 舵机，行 JSON 协议 |
| 9102 | X5 | 本机：语音服务通知表情“正在说话” |
| 9200 | 电脑 | 文字 → 音频字节 |
| 9300 | 电脑 | 收 X5 的录音 → 返回时已经让它说过话了 |

---

## 3. 目录结构

```
x5/                      跑在 RDK X5 上
  x5_p3_live_eyes.py       主程序：USB 收帧、手势判定、调度表情
  skin_source.py           ★ 数据源适配层（厂家协议不提供，需自己实现）
  gesture_features.py      特征提取（训练与推理共用）
  p3_board_numpy.py        SVM 推理（纯 numpy，不依赖 sklearn）
  p3_svm_params.npz        手势模型权重
  x5_face.py               表情绘制 + 好感度 + HDMI 面板
  touch_lines.py           触摸台词表（手势 × 好感度档位）
  roboeyes_x5.py           ILI9341 屏幕驱动
  tts_server.py            播报 / 唤醒 / 录音回传
  listener.py              唤醒词 + 端点检测
  body_server.py           舵机服务
  feetech.py               飞特 STS 系列串口驱动
  screen_test.py           刷六种纯色，排查屏幕问题
  kws_model/               唤醒词模型（6 MB，已附带）
  systemd/                 三个服务单元
  install.sh               安装 / 更新服务

pc/                      跑在电脑上
  voice_chat.py            录音 → ASR → 大模型 → 让 X5 说话
  tts_relay.py             文字 → 语音
  speaker.py               声纹（可选，默认关闭）
  enroll_voice.py          录三段话登记声纹
  say.py                   命令行发一句话给 X5
  x5sh.py                  通过 SSH 在 X5 上执行命令 / 传文件（声纹登记会用到）
  voice_config.example.json  配置样例（复制成 voice_config.json）

tools/
  fetch_models.py          下载 ASR / TTS 模型（仓库不带，太大）
  fetch_kws_model.py       重新下载唤醒词模型
```

---

## 4. 接线

### 4.1 电子皮肤（USB）

插 X5 任意 USB2 口。**设备标识、端点、帧格式由厂家协议决定，本仓库不包含这部分**——
这部分属于供货厂家的商业机密，而且不同厂家完全不同，所以没有通用实现。

要接你自己的皮肤，打开 `x5/skin_source.py`：文件开头写清了主程序只依赖的三个接口
（`open_skin()` / `FastDecoder` / `LiveEngine`），并给了一份"每次读取即一整帧"的最小实现示例，
照着自己的协议改这三个地方即可。`gesture_features.py` 与 `p3_svm_params.npz` 是本仓库的
特征与模型，接口补好后可以直接复用。

没有实现时程序仍能正常启动，表情、语音、舵机都不受影响，只是收不到触摸事件
（日志里 `skin 0 fps`）。

> 这根线对供电和接触很敏感。实测遇到过一天掉线十几次，表现为“设备能枚举但读不到数据”——换线即可。

### 4.2 小屏 ILI9341（SPI1，物理针号）

| 屏幕 | X5 针 | 说明 |
|---|---|---|
| VCC | 1 或 17 | 3.3 V |
| GND | 6 | |
| SDI / MOSI | 19 | |
| SCK | 23 | |
| **CS** | **24** | 对应 `spidev1.1` |
| **DC** | **16** | |
| **RST** | **18** | |
| LED（背光） | 3.3 V | 常亮 |
| SDO / MISO | 21 | 不需要（只写不读） |
| `T_*`（触摸） | — | 不需要 |

**CS、DC、RST 三根接错就是白屏**，详见第 7 节。

### 4.3 音频模块（I2S1）

| 模块 | X5 针 |
|---|---|
| VCC | 1 或 17（3.3 V） |
| GND | 9 |
| BCLK / SCK | 12 |
| LRCK / WS | 35 |
| DIN（X5 → 模块） | 40 |
| SD / DOUT（模块 → X5） | 38 |
| MCLK | 7 |

如果模块把功放和麦克风做成两组针脚（`BCLK/LRCLK/DIN` 和 `SCK/WS/SD`），**两组时钟要分别并在一起**接到 12 和 35。少接一组，功放只会出噪声、麦克风不出数据。

### 4.4 舵机（UART1）

| 舵机 | X5 针 |
|---|---|
| 信号 | 10 |
| 地 | 6 / 9 |
| 电源 | 独立 12 V（不要从 X5 取） |

多个舵机串联时**每个 ID 必须不同**（出厂都是 1），否则总线撞号，谁都动不了。

本项目默认按 **6 个舵机、ID 1～6** 配置。第一次上电前要逐个改 ID：

```sh
# 1. 总线上只接一个舵机, 先看清它的寄存器长什么样
python3 feetech.py dump 1

# 2. 把它改成 2 (改完断电再上电才生效), 然后 ping 确认
python3 feetech.py setid 1 2
python3 feetech.py ping

# 3. 换成下一个舵机, 同样改成 3、4、5、6, 最后 6 个一起接上
```

`setid` 会先读 5 号和 6 号寄存器判断这批货的 ID 存在哪一格（官方表是 5 号，我们这批偏了 1 字节），认不出来就拒绝写、让你先 `dump`。写入前建议只接一个舵机——两个同 ID 的会同时应答，改不干净。

装的时候数量不是 6 个，改 `body_server.py` 的启动参数：

```sh
python3 body_server.py --expect 1-4     # 4 个, ID 1~4
python3 body_server.py --expect 0       # 不检查, 扫到几个算几个
```

`body_server` 启动时会把"期望"和"实际应答"对比打日志，缺哪个 ID 直接写出来；`info` 命令也返回 `expect / online / missing`，所以上层能分清"装了 6 个"和"只认到 3 个"。中途接上舵机不用重启服务，发一句 `{"cmd":"rescan"}` 重扫即可。

---

## 5. 安装

### 5.1 X5 端

需要 Python 3.10（X5 官方镜像自带）和系统的 libusb（一般已有）。HDMI 面板要显示中文，需要装中文字体（`sudo apt install fonts-noto-cjk`）；没装的话汉字会变方框，其余功能不受影响。

```sh
# 依赖（系统 python3）
sudo pip3 install -r requirements-x5.txt

# 把 x5/ 整个目录放到 X5 上，例如 ~/xiaoxie/x5
cd ~/xiaoxie/x5
sudo sh install.sh 192.168.1.100     # 参数是电脑的 IP
```

`install.sh` 会生成三个 systemd 单元、设成开机自启并立刻启动：

```sh
systemctl status x5-eyes x5-tts x5-body
journalctl -b -u x5-eyes -f          # 看表情/皮肤日志
```

### 5.2 电脑端

```sh
pip install -r requirements-pc.txt
py tools/fetch_models.py --all       # 下载 ASR + TTS 模型（约 200 MB）
cp pc/voice_config.example.json pc/voice_config.json
# 编辑 voice_config.json: 填 api_key、x5_host（X5 的 IP）

py pc/tts_relay.py                   # 2000 端口：文字 → 语音
py pc/voice_chat.py                  # 9300 端口：录音 → 回答
```

`pc/x5sh.py` 是用来从电脑操作板子的小工具，需要先告诉它板子在哪：

```sh
# Windows
set X5_HOST=192.168.1.50
py pc/x5sh.py "systemctl status x5-eyes"
py pc/x5sh.py --put 本地文件 /远端路径

# Linux / macOS
export X5_HOST=192.168.1.50
python3 pc/x5sh.py "lsusb"
```

想开机自启：把 `pc/xiaoxie_pc.vbs.example` 改名成 `.vbs`，路径改对，放进
`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\`。

### 5.3 第一次自检

```sh
# 让 X5 说一句
py pc/say.py 你好，我是小蝎

# 屏幕刷六种纯色（先停表情服务）
sudo systemctl stop x5-eyes
python3 x5/screen_test.py
sudo systemctl start x5-eyes
```

---

## 6. 配置

`pc/voice_config.json`：

| 字段 | 说明 |
|---|---|
| `api_base` / `api_key` / `model` | 任何 OpenAI 兼容接口。默认地瓜 AI 平台，`deepseek-v4-flash` |
| `reasoning_effort` | `"none"` 关掉思维链，否则说话前要等一两百个 token 的“思考” |
| `x5_host` | X5 的 IP |
| `only_owner` | `true` 时只应答登记过声纹的人（默认关） |
| `speaker_threshold` | 声纹判定门限，默认 0.38 |
| `servo_count` | `0`（默认）= 问 X5 实际有几个舵机并自动跟上；填具体数字（如 `6`）= 写死，**不连 X5 也能定人设** |

`servo_count` 的两种用法：

- `"servo_count": 0`（默认）—— 启动时问 X5 的 `body_server`（9101 端口）。X5 知道自己**设计上**该有几个（`--expect`，默认 6），也报**现在实际**应答几个，所以模型能分三种情况说话：全都在 → "我身上串了 6 个"；只认到 3 个 → "设计 6 个，现在只认到 3 个"；一个都没接 → "身体还没装好"，且不给它身体动作工具。之后每 20 秒重查一次，中途接上舵机下一句就改口。
- `"servo_count": 6` —— 写死，完全不连 X5。没有板子、只想调对话和人设时用这个。

命令行也能临时覆盖：`py -3.10 voice_chat.py --servos 6`。

好感度参数在 `x5/x5_face.py` 开头：`DELTA`、`LOW_MAX`、`HIGH_MIN`。

舵机安全幅度在 `x5/body_server.py` 的 `SPAN_LIMIT`（默认 ±200 格 ≈ ±18°）。

---

## 7. 踩过的坑（重要）

这些都是实测撞出来的，能省你很多时间。

**① 小屏白屏 = CS 片选不对。**
屏幕 CS 接 24 号针，对应 `/dev/spidev1.1`。驱动里若写 `spi.open(1, 0)`（CSN0），屏幕永远不被选中：程序日志一切正常（`screen ready`、10 fps），屏幕就是全白。白屏先查 CS / DC / RST 三根。

**② 数字麦克风要求 64fs 的时钟，不能是 512fs。**
X5 默认给 I2S1 的 MCLK 是 24.5 MHz（512 倍采样率）。这类 MEMS 麦克风（INMP441 一类）的 SCK 规格是 0.5–3.2 MHz 且必须正好是 WS 的 64 倍，超了它就每个采样只吐一两个噪声位。表现是：录音有信号但完全无法识别。
解法是把 MCLK 改成 3.072 MHz：
```sh
echo 3072000 > /sys/kernel/debug/clk/dsp_i2s1_mclk/clk_rate
```
**这个设置不持久**：重启会丢，每次播放音频后驱动也可能改回去。所以 `listener.py` 里在启动时、运行中每两秒、以及每次说完话之后都重设一次。

**③ 必须用 32 位播放，16 位会把录音通道弄坏。**
这张 simple-card 只有一条 I2S 通路。用 `pcm_s16le` 播放会把 DAI 时隙切成 16 位，之后录音按 32 位去读就整段错位（表现为巨大直流偏置 + 持续噪声，而且不会自己恢复）。
所有播放统一 32 位：`-acodec pcm_s32le`。

**④ 舵机：先开扭矩，再发目标；顺序反了它“回执成功但不动”。**
另外 STS3215 的 EEPROM 参数区在这批货上整体比官方表偏移 1 字节，**控制区和反馈区的地址与官方一致**（扭矩 40、目标位置 42、当前位置 56、电压 62、温度 63），出厂参数区不要照官方表改。

**⑤ 唤醒词模型必须收到连续音频。**
为了省 CPU 加“安静帧不送识别”会等于把音频剪成有洞的流，流式解码器永远匹配不上。必须逐帧连续送。

**⑥ 麦克风电平很低，但要自适应增益。**
安静房间底噪约 −58 dB，正常说话只有 −41 dB，所以送识别前需要放大。但不能用固定倍数——离得近、说得响时会削顶，波形一平就认不出来了。用 `min(max_gain, 0.08/rms, 0.99/peak)` 算每段自己的增益。

**⑦ 声卡编号会变。**
重启后 `duplexaudioi2s1`（40 针）和板载 `es8326` 的卡号可能互换。程序里一律按名字访问：`plughw:CARD=duplexaudioi2s1,DEV=0`。

**⑧ 表情程序不能因为找不到皮肤就退出。**
早期版本用 `next(usb.core.find(...))`，没插皮肤直接抛 `StopIteration`，systemd 每 3 秒重启一次，小屏反复初始化，看起来就是黑屏。现在先起显示线程，再循环重试找皮肤。

**⑨ 播放时别让麦克风听见自己。**
答完一句开“追问窗口”时，要先等到一个安静帧再开始听，否则会把自己喇叭的尾音当成提问，自问自答。

**⑩ X5 没有电池，开机时间可能是 2000 年。**
时间不对 → 所有 HTTPS 证书校验失败 → 语音合成整条挂掉。`tts_server.py` 启动时会用 HTTP 响应头里的时间校正（不依赖证书）。

---

## 8. 模型

| 模型 | 位置 | 大小 | 说明 |
|---|---|---|---|
| 唤醒词 | `x5/kws_model/` | 6 MB | **已附带**，sherpa-onnx KWS，关键词“小蝎小蝎” |
| 语音识别 | `asr_model/` | 79 MB | Paraformer 中文，`tools/fetch_models.py --asr` |
| 语音合成 | `tts_local/` | 117 MB | VITS 中文，5 个音色，`--tts` |
| 声纹 | `sv_model/` | 40 MB | eres2net，可选，`tools/fetch_models.py --sv` |

唤醒词模型在 CPU 上约 12% 单核，可以常驻。想改成别的唤醒词，编辑 `kws_model/keywords_xiaoxie.txt` 即可（格式见同目录 `keywords.txt`）。

---

## 9. 已知限制

- 唤醒词只在“小蝎小蝎”上调过；换词需要重新验证误触发率。
- `tts_relay.py` 的第一选择是微软 Edge 的在线语音（晓伊），走的是公开接口，可能随时失效；失效 5 分钟内自动改用本地 VITS，不会中断。
- 手势模型训练数据来自少数几个人，换人、换贴附方式可能掉准确率。数据采集与训练脚本不在本仓库。
- 舵机只做了小幅摆动（±18°）以保证安全，做大动作要自己改限位。
- 声纹功能默认关闭，因为远场、短句时分数不稳，容易误拒。

---

## 10. 许可

MIT，见 `LICENSE`。用到了这些开源项目：

- [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) — 唤醒词、语音识别、语音合成、声纹
- [Pillow](https://python-pillow.org/) / [OpenCV](https://opencv.org/) — 绘图与面板
- [pyusb](https://github.com/pyusb/pyusb) — 读电子皮肤
- [edge-tts](https://github.com/rany2/edge-tts) — 在线语音
