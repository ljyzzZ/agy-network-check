"""Antigravity PreInvocation hook. Input may contain prompts; never log or forward it."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import getproxies, proxy_bypass

PROJECT_CONFIG = Path(".agents/agy-network-check.json")
CACHE = Path(os.getenv("XDG_CACHE_HOME") or
             (Path.home() / ("Library/Caches" if sys.platform == "darwin" else ".cache")))


def run(args, timeout):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                          stdin=subprocess.DEVNULL, check=False)


def mac_setting(*args):
    result = run(args, 0.5)
    if result.returncode:
        raise OSError("network state unavailable")
    return result.stdout


def network_state():
    # An unknown route disables cache reuse. The HTTPS probe can still run.
    if sys.platform == "darwin":
        proxy_settings = mac_setting("/usr/sbin/scutil", "--proxy")
        route = mac_setting("/sbin/route", "-n", "get", "default")
        routes = [line.strip() for line in route.splitlines()
                  if line.strip().startswith(("gateway:", "interface:"))]
        if not routes:
            raise OSError("default route unavailable")
        return [routes, mac_setting("/usr/sbin/scutil", "--nwi"), proxy_settings]
    if sys.platform.startswith("linux"):
        return [Path(p).read_text() for p in
                ("/proc/net/route", "/proc/net/if_inet6", "/etc/resolv.conf")]
    raise OSError("unsupported route snapshot")


def probe(url, timeout, proxy):
    args = ["curl", "-q", "--silent", "--head", "--proto", "=https",
            "--max-time", str(timeout), "--output", os.devnull,
            "--write-out", "%{http_code}"]
    # Apply Python's system HTTPS proxy on macOS when no environment proxy is set.
    if proxy is not None:
        args += ["--proxy", proxy]
    result = run(args + [url], timeout + 0.4)
    if result.returncode:
        return {5: "代理解析失败", 6: "DNS 解析失败", 7: "连接失败", 28: "连接超时",
                35: "TLS 握手失败", 60: "证书校验失败"}.get(result.returncode, "HTTPS 探测失败")
    code = int(result.stdout)
    if 200 <= code < 300 or code in (401, 403, 404, 405):
        return "ok"
    return "HTTP " + str(code)


def load_cache(state_dir):
    try:
        return json.loads((state_dir / "last.json").read_text())
    except (OSError, ValueError):
        return {}


def record(state_dir, row, cache):
    try:
        state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", dir=state_dir, delete=False) as tmp:
            json.dump(cache, tmp)
        os.replace(tmp.name, state_dir / "last.json")
        # Prune old metrics on the first write of a new day.
        today = state_dir / (time.strftime("%Y-%m-%d") + ".jsonl")
        if not today.exists():
            for path in state_dir.glob("????-??-??.jsonl"):
                if time.time() - path.stat().st_mtime > 7 * 86400:
                    path.unlink(missing_ok=True)
        with today.open("a", encoding="utf-8") as log:
            log.write(json.dumps(row, ensure_ascii=False) + "\n")
    except OSError:
        pass  # A metrics write cannot change the decision about this probe.


def check(config, state_dir):
    start = time.monotonic()
    mode, url = config["mode"], config["endpoint"]
    timeout, ttl = config["timeout_seconds"], config["cache_seconds"]
    parts = urlsplit(url)
    if (mode not in ("observe", "enforce") or parts.scheme != "https" or
            not parts.hostname or parts.username or parts.password or parts.query or
            parts.fragment or not 0 < timeout <= 3 or not 0 <= ttl <= 60):
        raise ValueError("invalid configuration")
    proxy_env = {k: v for k, v in os.environ.items() if k.lower().endswith("_proxy")}
    key, proxy, reason = None, None, None
    try:
        state = network_state()
        key = hashlib.sha256(json.dumps([state, sorted(proxy_env.items()), config],
                                        sort_keys=True).encode()).hexdigest()
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        if sys.platform == "darwin" and not any(k.lower() in ("https_proxy", "all_proxy") for k in proxy_env):
            settings = mac_setting("/usr/sbin/scutil", "--proxy")
            if re.search(r"(?:ProxyAutoConfigEnable|ProxyAutoDiscoveryEnable|SOCKSEnable)\s*:\s*1", settings):
                reason = "系统使用 PAC 或 SOCKS，无法确认探测路径"
            else:
                proxy = "" if proxy_bypass(parts.hostname) else getproxies().get("https", "")
        cached = load_cache(state_dir)
        if not isinstance(cached, dict):
            cached = {}
        hit = bool(reason is None and key and key == cached.get("key")
                   and 0 <= time.time() - cached.get("at", 0) < ttl)
        if hit:
            reason = "ok"
        elif reason is None:
            reason = probe(url, timeout, proxy)
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        hit, reason = False, "探测工具或网络状态不可用"
    success = reason == "ok"
    decision = "allow" if success else ("block" if mode == "enforce" else "would_block")
    row = dict(time=time.strftime("%Y-%m-%dT%H:%M:%S%z"), mode=mode, decision=decision,
               cache_hit=hit, reason=reason, elapsed_ms=round((time.monotonic()-start)*1000))
    entry = cached if hit else ({"key": key, "at": time.time()} if success and key else {})
    record(state_dir, row, entry)
    if decision == "block":
        return blocked("网络预检失败：" + reason + "。本次模型调用已拦截，请检查网络后重试。")
    return {}


def blocked(message):
    return {"terminationBehavior": "terminate", "injectSteps": [{"errorMessage": {"userMessage": message}}]}


def project_decision(workspace_paths):
    seen = set()
    for raw in workspace_paths:
        root = Path(raw)
        if not root.is_absolute():
            continue
        config_path = root.resolve() / PROJECT_CONFIG
        if config_path in seen:
            continue
        seen.add(config_path)
        try:
            data = config_path.read_text(encoding="utf-8")
        except FileNotFoundError:
            continue
        except OSError:
            return blocked("无法读取项目的网络预检配置，请检查文件权限。")
        config = {}
        try:
            config = json.loads(data)
            key = hashlib.sha256(os.fsencode(config_path)).hexdigest()[:16]
            decision = check(config, CACHE / "agy-network-check" / key)
        except Exception:
            if isinstance(config, dict) and config.get("mode") == "observe":
                print("网络检查器异常，观测模式放行。", file=sys.stderr)
                continue
            return blocked("项目网络预检配置或运行异常，本次模型调用已拦截。")
        if decision:
            return decision
    return {}


if __name__ == "__main__":
    payload = json.load(sys.stdin)
    print(json.dumps(project_decision(payload.get("workspacePaths", [])), ensure_ascii=False))
