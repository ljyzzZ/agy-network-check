# Antigravity 网络预检

## 安装和迁移

这个插件独立于项目。每台设备安装一次，然后在需要检查的项目中创建一份配置即可。macOS 需要 Antigravity CLI（`agy`）、Python 3.8+ 和 curl。Linux 路由检测尚未在真实宿主验证。

从 [v0.2.0 发布页](https://github.com/ljyzzZ/agy-network-check/releases/tag/v0.2.0) 下载 `agy-network-check-0.2.0.zip`，解压后在包含插件文件夹的目录运行 `agy plugin install ./agy-network-check`。也可以用 Git 安装同一版本：

```sh
git clone --branch v0.2.0 --depth 1 https://github.com/ljyzzZ/agy-network-check.git
agy plugin install ./agy-network-check
```

进入你在 Antigravity 中打开的项目根目录，运行下面两行：

```sh
mkdir -p .agents
cp -n "$HOME/.gemini/config/plugins/agy-network-check/example-config.json" .agents/agy-network-check.json
```

示例默认为 `observe`，需要拦截时将配置中的 `mode` 改为 `enforce`。重新打开会话，在桌面端「技能与自定义 → 已安装」可查看插件。无配置的项目直接放行。多个挂载目录分别检查，任一拦截即停止。已有旧版项目级 hook 时，迁移完成后移走旧副本，避免重复检查。

## 配置

编辑项目根目录的 `.agents/agy-network-check.json`。脚本在每次调用时重读配置。

| 字段 | 默认 | 用途 |
| --- | --- | --- |
| mode | observe | 只记录。改为 enforce 后，探测失败时明确终止本次模型调用并显示中文原因。 |
| endpoint | https://daily-cloudcode-pa.googleapis.com/ | 本机个人账号 agy 日志中观测到的服务主机；企业或其他部署请核实实际服务端点。配置为不含账号、令牌或查询参数的 HTTPS 地址。 |
| timeout_seconds | 2 | HTTPS 探测时限，最大 3 秒。 |
| cache_seconds | 10 | 成功结果的复用时间，上限 60 秒。填 0 可每次重测。 |

探测校验证书与主机名，不跟随重定向。2xx、401、403、404、405 表示该 HTTPS 服务有响应；例如当前主机的根路径返回 404。此判断只涉及连通性，不验证登录资格、推理可用性或出口 IP 白名单。探测遵循进程的代理环境；macOS 也读取系统静态 HTTPS 代理。系统 PAC／SOCKS 且无显式 HTTPS／ALL 代理环境时，记录“无法确认探测路径”。应用专用隧道及远程代理切换可能无法从本机识别。

本机路由、网络接口状态、代理设置或配置变化会使对应成功缓存失效；无法获取路由快照时每次重测。同一路由在预检后断线仍有短暂时间差。并发冷启动可能触发多次探测。退出、登录或同步等非模型流量不在这个 hook 的覆盖范围内。

## 看耗时与拦截效果

macOS 日志位于 `~/Library/Caches/agy-network-check/<项目配置路径摘要>/YYYY-MM-DD.jsonl`，Linux 默认在 `~/.cache/agy-network-check/`。设置 XDG_CACHE_HOME 时使用该路径。日志保存时间、模式、allow／would_block／block、原因、缓存命中和脚本耗时；耗时从 Python 脚本进入检查函数时开始。首次写入新一天日志时清理超过 7 天的旧文件。目录内的 last.json 只保存成功时间与状态摘要。

首次使用建议保留 observe。检查真实工作流的耗时与误报后，在目标工作区将 mode 改为 enforce 即可启用拦截。系统网络环境不确定时，提醒用户检查并手动重试。移走项目的配置即可停用该项目；卸载用户级插件可执行 `agy plugin uninstall agy-network-check`。

## 验证边界

在 macOS 的真实 agy 会话中，正常模型调用已通过；使用无服务的本地端口模拟失败时，enforce 返回中文提示、退出码 3、模型输入输出均为 0。模拟网络特征变化时成功缓存失效，失败后可以立即重试。桌面端可在「技能与自定义 → 已安装」查看用户级插件。

脚本捕获探测错误并生成明确的 hook 决策。若宿主没有加载插件，或整个 hook 命令在返回决策前崩溃、被宿主强制超时，实测 agy 仍可调用模型。该机制适合预检提醒与正常运行时的模型拦截；严格约束应用所有流量需使用网络层控制。

[Antigravity hooks](https://antigravity.google/docs/hooks/) · [插件格式](https://antigravity.google/docs/build-plugins/)
