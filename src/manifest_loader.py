# manifest_loader.py
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional
from urllib.parse import unquote, urlparse, urlunparse
import json
import logging
import os
import tempfile

logger = logging.getLogger(__name__)


class ReleaseError(RuntimeError):
    """自定义异常：manifest / release 处理错误。"""


@dataclass(frozen=True, slots=True)
class CheckVerResult:
    """版本检查中的 GitHub 仓库解析结果。"""

    repo: Optional[str] = None
    error: Optional[str] = None


def _resolve_path(file_path: str | Path) -> Path:
    """将路径解析为绝对路径；相对路径基于当前工作目录解析。"""
    if not isinstance(file_path, (str, Path)):
        raise TypeError("file_path 必须是字符串或 Path")
    return Path(file_path).expanduser().resolve()


def save_json(data: dict | list[dict], file_path: str | Path) -> Path:
    """原子写入 JSON，避免半写损坏文件。"""
    path = _resolve_path(file_path)
    temporary_path: Optional[Path] = None

    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary_name = tempfile.mkstemp(
            prefix=f".{path.name}.", suffix=".tmp", dir=path.parent, text=True
        )
        temporary_path = Path(temporary_name)

        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())

        os.replace(temporary_path, path)
    except (OSError, TypeError, ValueError) as exc:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                logger.warning("清理临时文件失败: %s", temporary_path)
        raise ReleaseError(f"无法保存 JSON 文件: {path}") from exc

    return path


def load_json(json_path: str | Path = "./releases.json") -> list[dict] | dict:
    """读取本地 JSON，并校验顶层类型。"""
    path = _resolve_path(json_path)
    try:
        with path.open("r", encoding="utf-8") as f:
            data: Any = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        raise ReleaseError(f"无法读取 JSON 文件: {path}") from exc

    if not isinstance(data, (list, dict)):
        raise ReleaseError(f"{path} 顶层必须是 JSON 数组或对象")
    if isinstance(data, list) and not all(isinstance(item, dict) for item in data):
        raise ReleaseError(f"{path} 数组元素必须全部是对象")
    return data


def extract_manifest_url(manifest: dict) -> str:
    """优先取 architecture.64bit.url，回退到顶层 url；去掉 query 参数。"""
    if not isinstance(manifest, dict):
        raise TypeError("manifest 必须是字典")

    url_64: Optional[str] = None
    architecture = manifest.get("architecture")
    if isinstance(architecture, dict):
        arch_64 = architecture.get("64bit")
        if isinstance(arch_64, dict) and isinstance(arch_64.get("url"), str):
            url_64 = arch_64["url"]

    top_url = manifest.get("url")
    if isinstance(top_url, list):
        top_url = next(
            (item for item in top_url if isinstance(item, str) and item.strip()), ""
        )

    selected_url = url_64 if isinstance(url_64, str) and url_64.strip() else top_url
    if not isinstance(selected_url, str) or not selected_url.strip():
        raise ValueError("manifest 缺少 url 或 architecture.64bit.url")

    parsed = urlparse(selected_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"无法解析下载地址: {selected_url}")
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, "", ""))


def extract_filename_from_url(url: str) -> str:
    """从 URL 路径提取并解码文件名。"""
    if not isinstance(url, str):
        return ""
    parsed = urlparse(url.strip())
    if not parsed.path:
        return ""
    return unquote(parsed.path.rstrip("/").rsplit("/", 1)[-1]).strip()


def _github_repo(value: str) -> Optional[str]:
    """从 GitHub URL 或 owner/repo 字符串中提取仓库。"""
    if not isinstance(value, str):
        return None
    text = value.strip().rstrip("/")
    if not text:
        return None

    parsed = urlparse(text)
    host = parsed.netloc.lower()
    path = parsed.path.strip("/") if parsed.scheme else text.strip("/")

    if host == "api.github.com":
        parts = path.split("/")
        if len(parts) >= 3 and parts[0] == "repos":
            path = "/".join(parts[1:3])
        else:
            return None
    elif host in {"github.com", "www.github.com"}:
        path = path
    elif parsed.scheme or "." in host:
        return None

    parts = [part for part in path.split("/") if part]
    if len(parts) >= 2:
        owner, repo = parts[:2]
        if owner and repo:
            if repo.lower().endswith(".git"):
                repo = repo[:-4]
            return f"{owner}/{repo}"
    return None


def github_repository(manifest: dict) -> CheckVerResult:
    """从 checkver、homepage 或 URL 中识别 GitHub 仓库。"""
    if not isinstance(manifest, dict):
        return CheckVerResult(error="manifest 必须是字典")

    checkver = manifest.get("checkver")
    if isinstance(checkver, dict):
        github_value = checkver.get("github")
        if github_value:
            repo = _github_repo(str(github_value))
            if repo:
                return CheckVerResult(repo=repo)
            return CheckVerResult(error="GitHub 仓库格式无效")

        for key in ("url", "github"):
            value = checkver.get(key)
            if isinstance(value, str):
                repo = _github_repo(value)
                if repo:
                    return CheckVerResult(repo=repo)
    elif isinstance(checkver, str):
        if checkver.strip().casefold() != "github":
            return CheckVerResult(error="字符串 checkver 值不受支持，仅支持 'github'")

    for key in ("homepage", "url"):
        value = manifest.get(key)
        if isinstance(value, str):
            repo = _github_repo(value)
            if repo:
                return CheckVerResult(repo=repo)

    autoupdate = manifest.get("autoupdate")
    if isinstance(autoupdate, dict) and isinstance(autoupdate.get("url"), str):
        repo = _github_repo(autoupdate["url"])
        if repo:
            return CheckVerResult(repo=repo)

    if checkver is None:
        return CheckVerResult(error="manifest 缺少 checkver")
    return CheckVerResult(error="无法推断 GitHub 仓库")


def scan_buckets(bucket_dir: str | Path) -> list[dict[str, Any]]:
    """扫描 bucket 下的 manifest，并返回应用摘要。"""
    root = _resolve_path(bucket_dir)
    if not root.is_dir():
        raise ReleaseError(f"bucket 目录不存在: {root}")

    items: list[dict[str, Any]] = []
    for path in sorted(root.glob("*.json"), key=lambda item: item.name.lower()):
        try:
            data = load_json(path)
            if not isinstance(data, dict):
                raise ReleaseError(f"manifest 顶层必须是对象: {path}")

            result = github_repository(data)
            items.append({
                "app_name": path.stem,
                "local_version": str(data.get("version", "")),
                "has_autoupdate": bool(data.get("autoupdate")),
                "github_repo": result.repo,
            })
        except ReleaseError as exc:
            logger.warning("跳过无效 manifest %s: %s", path.name, exc)
    return items


def parse_manifest(file_path: str | Path) -> dict[str, Any] | None:
    """读取 manifest，组装扫描条目；失败时返回 None。"""
    try:
        manifest_path = _resolve_path(file_path)
        manifest = load_json(manifest_path)
        if not isinstance(manifest, dict):
            raise ReleaseError(f"manifest 顶层必须是对象: {manifest_path}")

        url = extract_manifest_url(manifest)
        result = github_repository(manifest)
        return {
            "version": manifest.get("version", ""),
            "homepage": manifest.get("homepage", ""),
            "url": url,
            "repo": result.repo,
            "repo_error": result.error,
            "name": extract_filename_from_url(url) or manifest.get("name", ""),
            "manifest_path": str(manifest_path),
            "manifest": manifest,
        }
    except (ReleaseError, TypeError, ValueError) as exc:
        logger.error("读取 manifest 失败 %s: %s", file_path, exc)
        return None


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    buckets_root = Path(__file__).resolve().parent.parent / "bucket"
    file_path = buckets_root / "LiveContainer.json"
    result = parse_manifest(file_path)
    if result:
        print(json.dumps(result, ensure_ascii=False, indent=4))
    else:
        print(f"读取 manifest 失败: {file_path}")