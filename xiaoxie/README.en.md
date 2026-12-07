# Xiaoxie — an e-skin interactive robot

A little robot that reacts to your touch: **it enjoys being stroked, sulks when tapped, answers when you talk to it, and moves its body while doing so.**

Hardware: an RDK X5, a home-made 32×32 electronic skin, a small TFT, an I2S audio module, and Feetech serial servos.
All software is Python. It runs on the X5 (sensing + display) and on a PC (speech recognition, LLM, speech synthesis).

> This repo contains software only. The e-skin firmware and the 3D-printed mechanical parts are not included.
> **The e-skin USB protocol is the vendor's trade secret and is not published either** — see 4.1 and `x5/skin_source.py`.

[中文说明](README.md)

---

## 1. Features

| Feature | Detail |
|---|---|
| **Gesture recognition** | Stroke / tap / press, SVM classifier, ~70 fps, works across different people |
| **Animated face** | A glossy red-ball face on a 320×240 TFT: transitions, blinking, mouth moves while speaking; three affinity tiers |
| **Affinity** | 0–100, stroke +4, tap −8, press 0; persisted across power cycles; different faces and lines per tier |
| **Voice chat** | Say "小蝎小蝎" → it replies "在呢" → records your question → ASR → LLM → speaks the answer. After answering it keeps listening for 8 s, so you can follow up without the wake word |
| **Body control** | The LLM calls functions to nod / sway / release torque; 6 daisy-chained servos move in sync (count is configurable) |
| **HDMI panel** | Pressure heatmap, energy curve, event log and affinity on a monitor (separate process, does not slow down recognition) |

---

## 2. Architecture

```
                    ┌──────────────── RDK X5 ────────────────┐
  e-skin ═══USB═══> │ x5-eyes  gesture recog + face + TFT     │
                    │            │                           │
                    │            └──touch→ 9100 say a line    │
  TFT ═══SPI1═══>   │ x5-tts   wake word + TTS + recording    │
  audio ═══I2S1══>  │            ↕ 9102 mouth animation       │
  servo ═══UART1══> │ x5-body  servo service (9101)           │
                    └───────────────┬────────────────────────┘
                                    │ LAN
                    ┌───────────────┴──────── PC ────────────┐
                    │ voice_chat (9300)                      │
                    │   wav → ASR → LLM → reply text         │
                    │ tts_relay  (9200)                      │
                    │   text → speech (Edge / local / Baidu) │
                    └────────────────────────────────────────┘
```

**Why is speech on the PC?** The X5's CPU is busy with real-time sensing; ASR plus an LLM run in a few hundred milliseconds on a PC. The X5 only listens, records and plays. It can synthesise speech on its own, but there is no need to.

### Ports

| Port | Host | Purpose |
|---|---|---|
| 9100 | X5 | text in → speak it out (TCP/UDP) |
| 9101 | X5 | servos, line-delimited JSON |
| 9102 | X5 | local: TTS service tells the face "I am speaking" |
| 9200 | PC | text → audio bytes |
| 9300 | PC | receives the X5 recording |

---

## 3. Layout

```
x5/                      runs on the RDK X5
  x5_p3_live_eyes.py       main loop: USB frames, gesture decision, scheduling
  skin_source.py           adapter layer (vendor protocol NOT included — implement this)
  gesture_features.py      feature extraction (shared by training and inference)
  p3_board_numpy.py        SVM inference in pure numpy (no sklearn needed)
  p3_svm_params.npz        gesture model weights
  x5_face.py               face rendering + affinity + HDMI panel
  touch_lines.py           touch lines (gesture × affinity tier)
  roboeyes_x5.py           ILI9341 driver
  tts_server.py            playback / wake word / upload recordings
  listener.py              wake word + endpointing
  body_server.py           servo service
  feetech.py               Feetech STS serial driver
  screen_test.py           flash six solid colours to diagnose the TFT
  kws_model/               wake-word model (6 MB, included)
  systemd/                 three unit files
  install.sh               install / update the services

pc/                      runs on a PC
  voice_chat.py            wav → ASR → LLM → make the X5 speak
  tts_relay.py             text → speech
  speaker.py               voiceprint (optional, off by default)
  enroll_voice.py          record three clips to enrol a voice
  say.py                   send one sentence from the CLI
  x5sh.py                  run commands / copy files on the X5 over SSH (used by voice enrolment)
  voice_config.example.json  config template (copy to voice_config.json)

tools/
  fetch_models.py          download ASR / TTS models (too big to ship)
  fetch_kws_model.py       re-download the wake-word model
```

---

## 4. Wiring

### 4.1 E-skin (USB)

Any USB2 port on the X5. **The device ID, endpoint and frame format are defined by the vendor's
protocol, which this repo does not ship** — that part is the supplier's trade secret, and it differs
completely between vendors, so there is no generic implementation.

To hook up your own skin, open `x5/skin_source.py`. Its header documents the only three things the
main program depends on (`open_skin()` / `FastDecoder` / `LiveEngine`) and includes a minimal
example for the simple case of "one read == one full frame". Adapt those three to your protocol;
`gesture_features.py` and `p3_svm_params.npz` (this repo's features and model) can then be reused as-is.

Without that implementation the program still starts fine: face, speech and servos all work,
you just never receive touch events (`skin 0 fps` in the log).

> This cable is sensitive to contact quality. We have seen it re-enumerate a dozen times a day; the symptom is "the device enumerates but reads always time out". Replacing the cable fixed it.

### 4.2 TFT ILI9341 (SPI1, physical pin numbers)

| Display | X5 pin | Note |
|---|---|---|
| VCC | 1 or 17 | 3.3 V |
| GND | 6 | |
| SDI / MOSI | 19 | |
| SCK | 23 | |
| **CS** | **24** | maps to `spidev1.1` |
| **DC** | **16** | |
| **RST** | **18** | |
| LED (backlight) | 3.3 V | always on |
| SDO / MISO | 21 | not needed (write-only) |
| `T_*` (touch) | — | not needed |

**Getting CS, DC or RST wrong gives you a white screen** — see section 7.

### 4.3 Audio module (I2S1)

| Module | X5 pin |
|---|---|
| VCC | 1 or 17 (3.3 V) |
| GND | 9 |
| BCLK / SCK | 12 |
| LRCK / WS | 35 |
| DIN (X5 → module) | 40 |
| SD / DOUT (module → X5) | 38 |
| MCLK | 7 |

Some modules expose the speaker and the microphone as two separate pin groups (`BCLK/LRCLK/DIN` and `SCK/WS/SD`). Tie each clock pair together to pins 12 and 35. Missing one pair produces exactly two symptoms: the speaker only outputs noise and the microphone sends no data.

### 4.4 Servos (UART1)

| Servo | X5 pin |
|---|---|
| Signal | 10 |
| GND | 6 / 9 |
| Power | separate 12 V supply (do not power from the X5) |

When daisy-chaining, **every servo needs a different ID** (they all ship as 1). Duplicate IDs make the whole bus unresponsive.

This project assumes **6 servos with IDs 1–6**. Set the IDs up once before first power-on:

```sh
# 1. connect ONE servo to the bus and look at its registers first
python3 feetech.py dump 1

# 2. change it to 2 (power-cycle afterwards), then confirm
python3 feetech.py setid 1 2
python3 feetech.py ping

# 3. repeat with the next servo (3, 4, 5, 6), then connect all six
```

`setid` probes registers 5 and 6 to work out where this batch keeps the ID byte (the official table says 5; our batch is shifted by one byte). If neither looks like the current ID it refuses to write and asks you to `dump` first. Change one servo at a time — two servos sharing an ID both answer and you cannot tell them apart.

If your body has a different number, change it at start-up:

```sh
python3 body_server.py --expect 1-4     # 4 servos, IDs 1-4
python3 body_server.py --expect 0       # don't check, use whatever answers
```

`body_server` compares "expected" against "actually answering" at start-up and logs exactly which IDs are missing; the `info` command also returns `expect / online / missing`, so the upper layer can tell "six are installed" from "only three are recognised". Plugging a servo in later needs no restart — send `{"cmd":"rescan"}`.

---

## 5. Install

### 5.1 On the X5

Requires Python 3.10 (shipped with the official image) and libusb (usually present). The HDMI panel needs a CJK font (`sudo apt install fonts-noto-cjk`) to render Chinese; without it you get boxes, nothing else breaks.

```sh
sudo pip3 install -r requirements-x5.txt

# copy x5/ anywhere on the board, e.g. ~/xiaoxie/x5
cd ~/xiaoxie/x5
sudo sh install.sh 192.168.1.100     # argument: the PC's IP
```

`install.sh` writes three systemd units, enables them at boot and starts them:

```sh
systemctl status x5-eyes x5-tts x5-body
journalctl -b -u x5-eyes -f
```

### 5.2 On the PC

```sh
pip install -r requirements-pc.txt
py tools/fetch_models.py --all       # ASR + TTS models, ~200 MB
cp pc/voice_config.example.json pc/voice_config.json
# edit voice_config.json: api_key, x5_host (the X5's IP)

py pc/tts_relay.py                   # text → speech
py pc/voice_chat.py                  # recordings → answers
```

`pc/x5sh.py` is a small helper for driving the board from your PC. Tell it where the board is:

```sh
# Windows
set X5_HOST=192.168.1.50
py pc/x5sh.py "systemctl status x5-eyes"
py pc/x5sh.py --put local_file /remote/path

# Linux / macOS
export X5_HOST=192.168.1.50
python3 pc/x5sh.py "lsusb"
```

To autostart: rename `pc/xiaoxie_pc.vbs.example` to `.vbs`, fix the path inside, and put it in
`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\`.

### 5.3 First check

```sh
py pc/say.py Hello, I am Xiaoxie     # make the X5 speak

sudo systemctl stop x5-eyes          # solid colours: stop the face first
python3 x5/screen_test.py
sudo systemctl start x5-eyes
```

---

## 6. Configuration

`pc/voice_config.json`:

| Key | Meaning |
|---|---|
| `api_base` / `api_key` / `model` | any OpenAI-compatible endpoint. Defaults to the D-Robotics AI platform with `deepseek-v4-flash` |
| `reasoning_effort` | keep `"none"`; otherwise the model spends one or two hundred "thinking" tokens before every sentence |
| `x5_host` | IP of the X5 |
| `only_owner` | when `true`, only answers enrolled voices (off by default) |
| `speaker_threshold` | voiceprint threshold, default 0.38 |
| `servo_count` | `0` (default) = ask the X5 how many servos it has and follow changes; a number (`6`) = hard-code it, so **you can tune the persona with no X5 attached** |

`servo_count` has two modes:

- `"servo_count": 0` (default) — ask `body_server` on the X5 (port 9101). The X5 knows how many servos the body is **supposed** to have (`--expect`, default 6) and reports how many actually **answered**, so the model can speak three different ways: all present → "I have six servos"; only three answering → "six designed, three recognised"; none connected → "my body isn't fitted yet", and it is not given the body tools at all. Re-checked every 20 s, so plugging one in changes the next reply.
- `"servo_count": 6` — hard-code it and never contact the X5. Use this when there is no board around and you only want to work on the dialogue/persona.

You can also override it per run: `py -3.10 voice_chat.py --servos 6`.

Affinity constants live at the top of `x5/x5_face.py` (`DELTA`, `LOW_MAX`, `HIGH_MIN`).
Servo travel limit is `SPAN_LIMIT` in `x5/body_server.py` (±200 ticks ≈ ±18°).

---

## 7. Pitfalls we hit

Every item below cost us real debugging time.

**① White TFT = wrong chip select.**
The display's CS is on pin 24, i.e. `/dev/spidev1.1`. If the driver opens `spi.open(1, 0)` (CSN0), the display is never selected: logs look perfect (`screen ready`, 10 fps) while the screen stays white. Check CS / DC / RST first.

**② A digital microphone needs a 64fs clock, not 512fs.**
The X5 drives I2S1 MCLK at 24.5 MHz (512 × fs) by default. MEMS microphones such as the INMP441 specify SCK at 0.5–3.2 MHz and exactly 64 × WS; above that they emit one or two noise bits per sample. The symptom is a recording that has energy but can never be recognised.
Fix: force MCLK to 3.072 MHz.
```sh
echo 3072000 > /sys/kernel/debug/clk/dsp_i2s1_mclk/clk_rate
```
**It does not persist**: it is lost on reboot, and the driver may restore 24.5 MHz after playback. `listener.py` therefore rewrites it at start-up, every two seconds, and after every utterance.

**③ Playback must be 32-bit; 16-bit breaks the capture path.**
This simple-card has a single I2S data line. Playing `pcm_s16le` switches the DAI slot to 16 bits, and subsequent 32-bit capture is misaligned by the whole frame — a huge DC offset plus constant noise, with no self-recovery.
All playback goes through `-acodec pcm_s32le`.

**④ Servos: enable torque before sending a goal.**
In the opposite order the servo acknowledges every packet as successful but never moves. Also, on our batch the EEPROM parameter block is shifted by one byte compared with the official table; the control and feedback addresses do match (torque 40, goal position 42, present position 56, voltage 62, temperature 63). Do not write the factory block using the official table.

**⑤ The wake-word model needs a continuous stream.**
Skipping "quiet" frames to save CPU punches holes in the audio, and a streaming decoder can never match. Send every frame.

**⑥ The microphone is very quiet, but the gain must adapt.**
Noise floor is about −58 dB and normal speech only −41 dB, so gain is required. A fixed multiplier clips as soon as you speak loudly or move closer; a clipped waveform destroys the syllables. Use a per-block gain of `min(max_gain, 0.08/rms, 0.99/peak)`.

**⑦ ALSA card numbers change across reboots.**
`duplexaudioi2s1` (40-pin) and the onboard `es8326` swap indices. Always address by name: `plughw:CARD=duplexaudioi2s1,DEV=0`.

**⑧ The face process must survive a missing skin.**
An earlier version used `next(usb.core.find(...))`; with no skin plugged in it raised `StopIteration`, systemd restarted it every 3 s, and the TFT re-initialised in a loop — which looks exactly like a black screen. Now the display threads start first and the USB device is retried in a loop.

**⑨ Do not let the microphone hear the speaker.**
When opening the follow-up window, wait for one quiet frame before listening. Otherwise the tail of its own reply is taken as a new question and it answers itself.

**⑩ The X5 has no RTC battery; boot time may be in 2000.**
Wrong time breaks every HTTPS certificate check and takes the whole TTS chain down. `tts_server.py` corrects the clock from an HTTP `Date` header at start-up (no certificate needed).

---

## 8. Models

| Model | Where | Size | Note |
|---|---|---|---|
| Wake word | `x5/kws_model/` | 6 MB | **included**, sherpa-onnx KWS, keyword "小蝎小蝎" |
| ASR | `asr_model/` | 79 MB | Paraformer Chinese, `tools/fetch_models.py --asr` |
| TTS | `tts_local/` | 117 MB | VITS Chinese, 5 speakers, `--tts` |
| Voiceprint | `sv_model/` | 40 MB | eres2net, optional, `tools/fetch_models.py --sv` |

The wake-word model costs about 12 % of one core, so it can stay resident. To change the wake word, edit `kws_model/keywords_xiaoxie.txt` (format: see `keywords.txt`).

---

## 9. Known limitations

- Only "小蝎小蝎" has been tuned; a new wake word needs its own false-trigger evaluation.
- `tts_relay.py` prefers Microsoft Edge's online voice, which uses a public endpoint and may stop working at any time. On failure it falls back to local VITS within 5 minutes.
- The gesture model was trained on a handful of people; accuracy may drop with new users or a different mounting. Data collection and training scripts are not in this repo.
- Servo motion is deliberately small (±18°). Larger motions need your own limits.
- The voiceprint lock is off by default: scores are unstable for short, far-field utterances and tend to reject the owner.

---

## 10. License

MIT — see `LICENSE`. Built on:

- [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) — wake word, ASR, TTS, speaker embedding
- [Pillow](https://python-pillow.org/) / [OpenCV](https://opencv.org/) — drawing and the panel
- [pyusb](https://github.com/pyusb/pyusb) — reading the e-skin
- [edge-tts](https://github.com/rany2/edge-tts) — online speech
