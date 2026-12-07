# 怎么把东西传上来（队友版）

仓库：https://github.com/12345qqqde/a-home-for-robots

三步：**接受邀请 → 传文件 → 说一声**。下面按你会不会用命令行分两条路，任选一条。

---

## 第一步：接受邀请

队长在仓库 Settings → Collaborators 里加了你的 GitHub 账号后，你会收到一封邮件，也可能在 GitHub 通知里看到。

打开 https://github.com/notifications ，找到 `a-home-for-robots` 的邀请，点 **Accept invitation**。

没有邀请链接、也搜不到仓库，说明还没加你，找队长要。

---

## 第二步：传文件

### 路子 A：网页上传（不用装任何东西，最省事）

1. 打开 https://github.com/12345qqqde/a-home-for-robots
2. 点 **Add file → Upload files**
3. 把文件拖进页面（可以一次拖多个）
4. 下方 Commit changes 里写一句你传了什么，比如 `固件：表情模块 v3`
5. 点 **Commit changes**

传完刷新页面就能看到。

### 路子 B：GitHub Desktop（要改很多文件、想留历史）

1. 下载 https://desktop.github.com ，装好，用 GitHub 账号登录
2. File → Clone repository → 选 `a-home-for-robots`
3. 把文件放进对应目录
4. 左下角填一句说明 → **Commit to main** → **Push origin**

### 路子 C：命令行（熟手用）

```bash
git clone https://github.com/12345qqqde/a-home-for-robots.git
cd a-home-for-robots
# 放文件 / 改文件
git add -A
git commit -m "说明你改了什么"
git push
```

推送要认证，用 Personal Access Token 或 SSH key，GitHub 不支持密码推送。不想配这个就用路子 A。

---

## 放哪儿：目录约定

| 目录 | 放什么 |
| --- | --- |
| `firmware/` | 下位机固件、ESP32-S3 代码 |
| `cad/` | 结构件、工程图（导出的 STL 别放，太大） |
| `docs/` | 设计文档、接线说明、BOM |
| `media/` | 演示视频、截图 |

一人一个目录，或者一个模块一个子目录，别几个人同时改同一个文件，容易冲突。

---

## 几条硬规矩

- **不要传密钥**：API Key、授权码、个人令牌、账号密码，一个都不要进仓库。手册专门提醒过，误传要立刻撤销重发。
- **单个文件别超 100 MB**。STEP、大 PDF、视频不要进仓库，走 GitHub 的 Release 附件，或者发群里。
- **推不上去先别反复试**：看报错是什么。认证失败就换路子 A 网页上传。
- **提交到平台后不要再换内容**：两轮初审用同一锁定版本。

---

## 传完说一声

在群里说一句「传了什么、在哪个目录」，队长核对一遍，别让同一份东西传两遍。
