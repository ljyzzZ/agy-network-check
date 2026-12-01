"""Local stdio MCP app for the network check's project settings."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
from urllib.parse import unquote, urlsplit

from check import PROJECT_CONFIG

PLUGIN = Path(__file__).resolve().parent
URI = "ui://agy-network-check/settings.html"
MIME = "text/html;profile=mcp-app"
MODES = ("observe", "enforce")
RESOURCE = {"uri": URI, "name": "网络预检", "mimeType": MIME}
TOOLS = [
    {"name": "open_settings", "title": "网络预检", "description": "选择本机项目，查看网络预检模式。",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
     "_meta": {"ui": {"resourceUri": URI}, "com.google.antigravity/ui": {
         "entrypoints": [{"type": "global", "title": "网络预检"},
                         {"type": "aux_pane", "title": "网络预检"}]}}},
    {"name": "set_mode", "description": "为选中的本地项目保存网络预检模式。",
     "inputSchema": {"type": "object", "properties": {
         "path": {"type": "string"}, "mode": {"type": "string", "enum": list(MODES)},
         "revision": {"type": "string"}}, "required": ["path", "mode", "revision"],
         "additionalProperties": False}, "_meta": {"ui": {"visibility": ["app"]}}},
]


def projects():
    folders = {}
    for file in sorted((Path.home() / ".gemini/config/projects").glob("*.json")):
        try:
            data = json.loads(file.read_text(encoding="utf-8"))
            resources = data.get("projectResources", {}).get("resources", [])
            for resource in resources:
                uri = resource.get("folderUri") or resource.get("gitFolder", {}).get("folderUri", "")
                url = urlsplit(uri)
                if url.scheme != "file" or url.netloc not in ("", "localhost"):
                    continue
                path = Path(unquote(url.path))
                if path.is_absolute() and path.is_dir():
                    folders[str(path.resolve())] = data.get("name") or path.name
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return folders


def read_config(path):
    if path.parent.is_symlink() or path.is_symlink():
        raise ValueError("配置路径含符号链接，请手动编辑该配置。")
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return None, "new"
    config = json.loads(raw)
    if not isinstance(config, dict) or config.get("mode") not in MODES:
        raise ValueError("配置缺少有效模式，请检查项目配置文件。")
    return config, hashlib.sha256(raw).hexdigest()


def list_settings():
    rows = []
    for path, name in sorted(projects().items(), key=lambda item: (item[1], item[0])):
        row = {"path": path, "name": name}
        try:
            config, revision = read_config(Path(path) / PROJECT_CONFIG)
            row.update(mode=config["mode"] if config else None, revision=revision)
        except (ValueError, OSError) as error:
            row["error"] = str(error)
        rows.append(row)
    return {"projects": rows}


def set_mode(path, mode, revision):
    if path not in projects() or mode not in MODES:
        raise ValueError("请选择列表中的本机项目和有效模式。")
    target = Path(path) / PROJECT_CONFIG
    if target.parent.is_symlink():
        raise ValueError("配置目录为符号链接，请手动编辑该配置。")
    target.parent.mkdir(mode=0o700, exist_ok=True)
    # Serialize writes across app windows and MCP server processes on macOS/Linux.
    import fcntl
    directory = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(directory, fcntl.LOCK_EX)
        config, current = read_config(target)
        if revision != current:
            raise ValueError("项目配置已更改，请刷新后再选择模式。")
        if config is None:
            config = json.loads((PLUGIN / "example-config.json").read_text())
        config["mode"] = mode
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
            try:
                if current != "new":
                    os.fchmod(tmp.fileno(), target.stat().st_mode & 0o777)
                tmp.write((json.dumps(config, ensure_ascii=False, indent=2) + "\n").encode())
                tmp.flush()
                os.replace(tmp.name, target)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
    finally:
        os.close(directory)
    return list_settings()


def result(data):
    return {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
            "structuredContent": data}


def dispatch(method, params):
    if method == "initialize":
        versions = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
        requested = params.get("protocolVersion")
        return {"protocolVersion": requested if requested in versions else versions[-1],
                "capabilities": {"tools": {}, "resources": {}},
                "serverInfo": {"name": "agy-network-check", "version": "0.3.0"}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "resources/list":
        return {"resources": [RESOURCE]}
    if method == "resources/templates/list":
        return {"resourceTemplates": []}
    if method == "resources/read" and params.get("uri") == URI:
        html = (PLUGIN / "settings.html").read_text(encoding="utf-8")
        sdk = (PLUGIN / "vendor/mcp-apps-2.0.4.js").read_text(encoding="utf-8")
        return {"contents": [dict(RESOURCE, text=html.replace("/* MCP_APPS_SDK */", sdk))]}
    if method == "tools/call":
        try:
            if params["name"] == "open_settings":
                return result(list_settings())
            if params["name"] == "set_mode":
                return result(set_mode(**params.get("arguments", {})))
            raise ValueError("未知工具。")
        except (KeyError, TypeError, ValueError, OSError) as error:
            return {"isError": True, "content": [{"type": "text", "text": str(error)}]}
    raise KeyError(method)


if __name__ == "__main__":
    for line in sys.stdin:
        reply = {"jsonrpc": "2.0", "id": None}
        try:
            request = json.loads(line)
            if "id" not in request:
                continue
            reply["id"] = request["id"]
            reply["result"] = dispatch(request["method"], request.get("params", {}))
        except KeyError:
            reply["error"] = {"code": -32601, "message": "Unknown method or resource"}
        except (ValueError, TypeError, OSError) as error:
            reply["error"] = {"code": -32603, "message": str(error)}
        print(json.dumps(reply, ensure_ascii=False), flush=True)
