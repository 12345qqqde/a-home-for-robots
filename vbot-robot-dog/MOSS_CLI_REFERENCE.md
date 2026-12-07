# MOSS CLI 接入参考（RDK Studio 的 Agent CLI）

MOSS 是 RDK Studio 内嵌的 coding agent harness，npm 包名 `@rdk-moss/agent`，
bin 名 `moss`。RDK Studio 1.7.2 里打包的是 v0.38.0，npm 公开版 v0.32.0。

## 安装

```bash
cd D:/视觉抓取/_moss
npm install @rdk-moss/agent@0.32.0 --registry=https://registry.npmmirror.com
./node_modules/.bin/moss --version    # moss v0.32.0
```

要求 Node >= 22.16（本机 v22.22.2 ✓）。配置目录
`C:\Users\sunjunjie\AppData\Roaming\moss\config.json`。

## 关键坑：Git Bash 路径转换

**所有带板端绝对路径的 moss 命令必须先 `export MSYS_NO_PATHCONV=1`**，
否则 `/home/sunrise/ws` 会被转成 `D:/WorkBuddy/.../home/sunrise/ws`，
报 `No such file` / `Cannot stat`。同 `adb push` 的坑。

## 设备管理

```bash
moss device add rdk-s600 10.20.40.36 --user sunrise --kind rdk \
     --key ~/.ssh/id_ed25519_rdk
moss device list
moss device test rdk-s600        # 连接并读身份信息
moss device remove <id>
```

凭据只存环境变量引用（`--password-env VAR`），值不写进 devices.json。

### fleet 只读并行探测（最有用的部分）

```bash
moss device fleet <probe> --devices rdk-s600 [--concurrency N]
```

| probe | 内容 |
|---|---|
| `info` | 主机名 / OS / 内核 / 板型 / CPU / 内存 / uptime / load |
| `resources` | 内存 + load + 全部挂载点 df |
| `temperature` | 所有 thermal zone（BPU 4 核各有 2 个温度点） |
| `robotics` | ROS 发行版路径、ros2 可执行位置 |
| `network` | 各网口 IP + 默认路由 |
| `cameras` | `/sys/class/video4linux` 下的相机 |
| `processes` | Top 25 进程 |
| `file_list <path>` | 列目录 |
| `file_read <path>` | 读文件 |

退出码：0 全成功，1 有失败（输出里有 `partial` / `all-fail`）。

## 能力清单（`moss capabilities`）

```
surfaces: tui · repl · headless · sdk
built-in slash commands: 49
tools: 51 built-in (13 device)
skills: 30 (user 级，含 lark-* 全家桶 + article-writer + forum-post)
MCP: 1 — rdk-docs
devices: 1 — rdk-s600
```

## 13 个 device 工具（v0.38.0 里有，npm 版需确认）

从 RDK Studio 的 app.asar `dist-cli/server/agent/tools/` 提取到 `/tmp/rs_*.js`：

| 文件 | 作用 |
|---|---|
| `device-ros-tools.js` | `ros_topic_summary`：topic 数、带类型 topic、节点列表、ROS_DOMAIN_ID、launch 进程检查 |
| `device-camera-tools.js` | 相机枚举 |
| `device-diagnostic-tools.js` | 诊断 |
| `device-file-tools.js` | 板端文件读写 |
| `device-apply-patch-tool.js` | 打补丁 |
| `device-ssh-helper.js` | SSH 底层（32KB，最大） |
| `device-exec-policy.js` | 执行策略 / 危险命令闸门 |
| `device-danger-gate.js` | 危险操作拦截 |
| `device-desktop-tools.js` | 远程桌面 |
| `device-audio-tools.js` | 音频 |
| `device-flash-tools.js` | 烧录 |
| `device-workflow-verify-tool.js` | 工作流验证 |
| `device-manager-tools.js` | 设备管理（26KB） |

`ros_topic_summary` 的实现要点：先 `buildTrosSourceLoopBash()` 找并 source
`/opt/tros/setup.bash` 或 `/opt/ros/<distro>/setup.bash`，然后 `ros2 topic list -t`
+ `ros2 node list`，topic=0 时提示查 launch 进程和 `ROS_DOMAIN_ID`。超时 12s。

## skill / mcp 管理

```bash
moss skill list [--json]              # schema: moss_skill_list.v1
moss skill create <name>              # 生成 .moss/skills/<name>/SKILL.md
moss skill validate <name|path> [--json]   # moss_skill_validate.v1
moss skill install <dir|git|npm> [--workspace] [--name n] [--yes]
moss skill update [name] / lock

moss mcp add <name> <cmd...>          # stdio
moss mcp add <name> <url> [--header k=v]   # http
moss mcp add --project <name> ...     # 写 .moss/mcp.json 而非用户级
moss mcp list / test <name> / remove <name>
```

值支持 `${ENV_VAR}` 引用。已有 `rdk-docs`（stdio npx）。

## 其他顶层命令

`chat` `task` `review` `config` `loop` `superagent` `rules` `remember`
`setup` `init` `goal` `capabilities`

`moss goal "make tests pass" --accept "npm test"` 是带验证的运行模式。

## 板端工作区位置（重要）

已从 `/root/ws` 迁到 **`/home/sunrise/ws`**（含 `ob_src`）。
原因：moss device 用 `sunrise` 账号登录，而 `/root` 是 755，sunrise 进不去，
`file_list /root/ws` 会失败。`/home/sunrise/ws` 下已 `chown -R sunrise:sunrise`。

```
/home/sunrise/ws/
├── robot_vision/            项目主包（含 config/ros_params.yaml）
├── robot_vision_interfaces/ 自定义消息
├── scripts/
└── ob_src/                  Orbbec SDK ROS2 wrapper 源码
```

编译产物仍在 `/root/ws/install` 和 `/root/ob_ws/install`（root 权限，
sunrise 读得到但写不了）。如需 sunrise 侧编译，要在 `/home/sunrise/ws` 重新
`colcon build`。

## 云端配置（RDK Studio 侧）

`resources/rdkstudio-runtime-env.json`：
```
RDK_STUDIO_MOSS_BASE_URL = https://rdkstudio.d-robotics.cc/rdkstudio/gateway/v1
RDK_ACCOUNT_CLOUD_ORIGIN = https://rdkstudio.d-robotics.cc/rdkstudio
WECHAT_LOGIN_ENABLED = 1
```
RDK Studio 内嵌 API 监听本地 **8787** 端口（`embedded-api-port.json`），
仅在 Studio 运行时存在。
