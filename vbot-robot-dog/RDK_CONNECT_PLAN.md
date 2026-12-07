# 地瓜机器人接入进度

诊断时间：2026-12-05
设备 SN：`8010006CHQ26F4A0029`｜OTA `V1.6.0`｜当前 IP `10.20.40.96`

---

## 一、网络已打通 ✅

| 项目 | 值 |
|---|---|
| 本机 IP | `10.20.40.67`（WLAN，10.20.40.0/24）|
| 机器人 IP | `10.20.40.96`（同网段）|
| ping | 3/3 收到，平均 16ms（最短 6ms，最长 35ms）|

> 机器人 IP 已从 `192.168.148.118` 变为 `10.20.40.96`（换了 WiFi）。
> App 里的 WiFi IP 会随网络变化，以 App 最新显示为准。

### 开放端口

| 端口 | 服务 | 说明 |
|---|---|---|
| **22** | OpenSSH | 接受 `publickey,password` |
| **2222** | OpenSSH（调试口）| **只接受 publickey**，不收密码 |
| 8080 | Python SimpleHTTP 0.6 | HLS 录像服务（DVR）|

其余探测端口（21/23/80/443/1883/5000/5555/6666/8000/8081/8443/8888/9000/9090/9999/10000/11311/3478/4500/554/1935/8554）全部关闭。

### 8080 录像服务内容

```
dvr_index.json                          HLS VOD 索引
http_server.log                         空
lost+found/
vod_20260913_145141_20260913_145151/    2026-09-13 的 10 秒录像
  ├── playlist.m3u8                     HLS v7，6s 分片
  ├── init.mp4
  ├── segment_00000.m4s
  ├── segment_00001.m4s
  └── thumbnail.jpg
```

录像缩略图显示：机器人第一人称视角，展厅/科技馆环境，有参观者入镜。

---

## 二、卡在 SSH 凭据 ❌

### 22 端口：默认密码全部失败

已试 6 组，全部 `AuthenticationException`：

```
root/root          root/sunrise       root/123456
sunrise/sunrise    ubuntu/ubuntu      root/admin
```

> 地瓜 RDK 裸板默认是 `root/root`，这台不是裸板——是成品机器人，密码已被厂商改过。

### 2222 端口：只接受公钥

```
root@10.20.40.96: Permission denied (publickey).
paramiko: BadAuthenticationType
```

这个口不接受密码，只能用密钥。

---

## 三、解决方式：给我加一条公钥

已生成专用密钥对（不带密码，方便自动化）：

**私钥**：`~/.ssh/id_ed25519_rdk`
**公钥**：

```
ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIKG3sYf9lAKxI3k3stXITuRBeTuP+L3pmgRq8kvNPR7p workbuddy-rdk-dev
```

### 你需要在机器人上执行（任选其一）

**方式 1：能连显示器/键盘，或有串口**

```bash
mkdir -p ~/.ssh && chmod 700 ~/.ssh
echo 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIKG3sYf9lAKxI3k3stXITuRBeTuP+L3pmgRq8kvNPR7p workbuddy-rdk-dev' >> ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
```

**方式 2：你已经知道 SSH 密码**，告诉我，我用密码登录后自己加公钥（一次搞定）。

**方式 3：厂商提供云端/手机 App 调试入口**，用它加公钥。

加好后我就能免密登录，开始开发。

---

## 四、已装好的工具

### rdk-docs MCP（地瓜官方文档检索）

写入 `~/.workbuddy/mcp.json`，自检 `OK 13 tools`：

```
get_status, list_manuals, search_docs, get_page, list_toc, search_skills,
get_skill, community_account, prepare_community_publish, publish_case,
publish_skill, publish_forum_post, get_publication_status
```

官方文档说 6 个，实际 0.4.2 版有 13 个（多出社区发布能力）。

Windows 必须用 `cmd /c` 包装 npx：
```json
"rdk-docs": {
  "command": "cmd",
  "args": ["/c", "npx", "-y", "--registry=https://registry.npmmirror.com", "rdk-docs-mcp@latest"]
}
```

备份：`~/.workbuddy/mcp.json.bak`

> `search_skills` / `get_skill` 依赖 GitHub raw，本机超时返回 `catalog_unavailable`，文档检索不受影响。
> **MCP 需重启 WorkBuddy 后工具才挂上。**

### 3 个官方 Skill

`~/.workbuddy/skills/` 下：`rdk-docs`、`forum-post`、`article-writer`
（安装器同时写入了 cursor / claude / codex / zcode / dsh / agents 目录）

---

## 五、查到的官方开发工具

### RDK Studio（主力客户端）

- 下载：`https://developer.d-robotics.cc/rdkstudio`（Windows / Mac）
- 手册：`https://developer.d-robotics.cc/rdk_studio_doc/`
- **SSH 添加设备**：只要网络可达且 SSH 可用就能加，是最通用入口
- 烧录镜像（SD 卡 / 板载）、设备管理、扩展中心技能

### NodeHub

200+ 开源算法与应用一键部署，`developer.d-robotics.cc` 首页进入。

### 板端工具（设备自带）

| 工具 | 用途 |
|---|---|
| `hrt_model_exec` | 模型推理、性能分析（perf）、模型信息 |
| `hrt_bin_dump` | 模型 layer dump |
| `rdk-miniboot-update` | miniboot 升级 |
| `rdk-backup` | 系统备份成可烧录镜像 |

### 板端默认信息（裸 RDK 板）

- 串口：root/root；波特率 X3=921600，X5=115200
- 有线网口静态 IP：`192.168.127.10/24`，网关 `192.168.127.1`
- X5 闪连口（USB Device）：`192.168.128.10/24`

---

## 六、设备形态判断

从录像缩略图和端口特征看，这是一台**带相机的移动机器人**（展厅/导览类），不是裸 RDK 开发板：

- 有第一人称彩色相机视角
- 有 HLS 录像服务（`/dvr/` 路径，2026-09-13 有录像记录）
- SSH 开了两个口（22 收密码、2222 只收公钥），典型的厂商调试配置
- 有手机 App（设备 SN / WiFi IP / OTA 版本 / 急停按钮）
- 密码不是 RDK 默认的 `root/root`

**待确认**：具体型号与厂商。它可能基于 RDK X3/X5，但有厂商自己的 SDK 封装——开发方式可能不同于裸板。

---

## 七、下一步

1. **打通 SSH**（加公钥或给密码）← 当前阻塞
2. 登录后确认板型与环境：
   ```bash
   cat /etc/version
   cat /proc/device-tree/model
   cat /etc/os-release
   hbinfo / hrut_somstatus   # BPU 算力与温度
   ```
3. 确认可用模型与算法：NodeHub / Model Zoo
4. 确认能否跑 `robot_vision` 视觉栈（需 ROS 2 + 相机支持）
5. 装 RDK Studio 做设备管理与烧录
