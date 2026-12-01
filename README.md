# Antigravity 网络预检

在 Antigravity 调用 Gemini 前，用一条 HTTPS 请求检查服务是否可达。你可以只记录结果（`observe`），或在探测失败时拦住这次调用并显示原因（`enforce`）。插件每台设备安装一次，各项目独立启用。

## 一键复制给 Agent

在**要启用检查的项目**里打开 Agent，复制下面整段发送。新项目会开启拦截，已有项目会沿用原配置。

```text
请从 https://github.com/ljyzzZ/agy-network-check 安装 v0.3.0 到 Antigravity：在临时目录克隆该标签，用 agy plugin validate 校验，再用 agy plugin install 做用户级安装。
在当前项目根目录创建 .agents/agy-network-check.json，使用插件的 example-config.json，把 mode 改为 enforce。已有配置就保留。
最后用 agy plugin list 确认插件已启用，并告诉我项目配置路径和实际模式。
```

## 手动安装

需要 Antigravity CLI（`agy`）、Python 3.8+ 和 curl。已在 macOS 验证。也可以下载 [v0.3.0 源码包](https://github.com/ljyzzZ/agy-network-check/archive/refs/tags/v0.3.0.zip) 后解压安装。

```sh
git clone --depth 1 --branch v0.3.0 https://github.com/ljyzzZ/agy-network-check.git
agy plugin install ./agy-network-check
```

## 在桌面端选择模式

Antigravity App 2.34.0 及以上：在左侧 **扩展插件 → 网络预检** 打开配置页，选择项目，核对路径后点 **仅观察** 或 **拦截调用**。出现「已保存」后，下一次模型调用就使用新模式。切换由本机插件保存，无需向 Gemini 发送消息。升级后若侧栏尚未出现入口，退出并重新打开 Antigravity。新增本地项目后可点击 **刷新**。每个文件夹独立配置。

「已安装」里的开关控制整个插件。CLI 或旧版桌面端可以手动设置：进入目标项目根目录，复制示例配置。示例默认为 `observe`，要开启拦截就改为 `enforce`。

```sh
mkdir -p .agents
if [ ! -e .agents/agy-network-check.json ]; then
  cp -n "$HOME/.gemini/config/plugins/agy-network-check/example-config.json" .agents/agy-network-check.json
fi
```

换设备时重复安装即可，示例配置随插件提供。没有配置文件的项目会跳过检查。若从项目级旧版迁移，启用新版后请移走旧插件，避免重复探测。

## 如何确认生效

桌面端打开 **技能与自定义 → 已安装**，应能看到 `agy-network-check`。在已配置的项目里新开会话并发送消息，然后检查 `~/Library/Caches/agy-network-check/<项目配置路径摘要>/YYYY-MM-DD.jsonl`。设置了 `XDG_CACHE_HOME` 时，日志在该目录下的 `agy-network-check/`。

| 日志中的 decision | 含义 |
|---|---|
| `allow` | 探测成功，或命中成功缓存，继续调用模型 |
| `would_block` | 探测失败，观测模式记录原因并放行 |
| `block` | 探测失败，拦截模式终止本次模型调用 |

默认超时 **2 秒**（`timeout_seconds`），成功结果缓存 **10 秒**（`cache_seconds`）。网络或代理状态变化会使对应缓存失效。探测只验证配置中 `endpoint` 的 HTTPS 连通性，无法判断账号资格；探测通过后网络仍可能变化。若整个 hook 崩溃或被宿主强制超时，Antigravity 仍可能调用模型。

停用单个项目时移走它的配置文件。卸载插件用 `agy plugin uninstall agy-network-check`。
