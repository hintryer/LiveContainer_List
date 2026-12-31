# manifest_loader.py
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Optional,Dict
from types import SimpleNamespace
from urllib.parse import unquote, urlparse, urlunparse
import json
import logging
import os
import tempfile

logger = logging.getLogger(__name__)

@dataclass
class AppManifest:
    """应用清单解析对象

    :param version: 清单内版本号
    :param homepage: 项目主页链接
    :param description: 项目简介
    :param url: 下载地址
    :param repo: GitHub 仓库 owner/repo
    :param repo_error: 仓库解析错误信息，正常为 None
    :param name: 应用名称
    :param manifest_path: 清单文件本地路径
    :param manifest: 原始 manifest 字典
    :param updated_at: asset 更新时间
    """
    version: str
    homepage: str
    """清单内版本号"""
    description: str
    url: str
    repo: Optional[str]
    repo_error: Optional[str]
    name: str
    manifest_path: str
    manifest: Dict
    updated_at: Optional[str] = None
    
class ReleaseError(RuntimeError):
    """自定义异常：manifest / release 处理错误。"""


@dataclass(frozen=True, slots=True)
class RepositoryResult:
    """GitHub 仓库解析结果，同时保留失败原因。"""

    repo: str | None
    error: str | None = None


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
        message = f"无法保存 JSON 文件: {path}"
        logger.error("%s: %s", message, exc)
        raise ReleaseError(message) from exc

    return path


def load_json(json_path: str | Path = "./releases.json") -> list[dict] | dict:
    """读取本地 JSON，并校验顶层类型。"""
    path = _resolve_path(json_path)
    try:
        with path.open("r", encoding="utf-8") as f:
            data: Any = json.load(f)
    except (OSError, json.JSONDecodeError) as exc:
        message = f"无法读取 JSON 文件: {path}"
        logger.error("%s: %s", message, exc)
        raise ReleaseError(message) from exc

    if not isinstance(data, (list, dict)):
        raise ReleaseError(f"{path} 顶层必须是 JSON 数组或对象")
    if isinstance(data, list) and not all(isinstance(item, dict) for item in data):
        raise ReleaseError(f"{path} 数组元素必须全部是对象")
    return data


def extract_manifest_url(manifest: dict) -> str:
    """优先取 architecture.64bit.url，再回退到顶层 url 或 autoupdate.url。"""
    if not isinstance(manifest, dict):
        raise TypeError("manifest 必须是字典")

    candidates: list[Any] = []
    architecture = manifest.get("architecture")
    if isinstance(architecture, dict):
        arch_64 = architecture.get("64bit")
        if isinstance(arch_64, dict):
            candidates.append(arch_64.get("url"))

    candidates.append(manifest.get("url"))

    autoupdate = manifest.get("autoupdate")
    if isinstance(autoupdate, dict):
        candidates.append(autoupdate.get("url"))

    selected_url: str | None = None
    for candidate in candidates:
        if isinstance(candidate, list):
            candidate = next(
                (item for item in candidate if isinstance(item, str) and item.strip()),
                None,
            )
        if isinstance(candidate, str) and candidate.strip():
            selected_url = candidate.strip()
            break

    if not selected_url:
        raise ValueError("manifest 缺少 url、architecture.64bit.url 或 autoupdate.url")

    parsed = urlparse(selected_url)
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


def _github_repo(value: str) -> str | None:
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
        pass
    elif parsed.scheme or "." in host:
        return None

    parts = [part for part in path.split("/") if part]
    if len(parts) >= 2:
        owner, repo = parts[:2]
        if owner and repo:
            if repo.lower().endswith(".git"):
                repo = repo[:-4]
            return f"{owner}/{repo}" if repo else None
    return None


def github_repository(manifest: dict) -> RepositoryResult:
    """从 checkver、homepage 或 URL 中识别 GitHub 仓库。"""
    if not isinstance(manifest, dict):
        message = "manifest 必须是字典"
        logger.warning("%s，实际类型: %s", message, type(manifest).__name__)
        return RepositoryResult(None, message)

    checkver = manifest.get("checkver")
    if isinstance(checkver, dict):
        github_value = checkver.get("github")
        if github_value:
            repo = _github_repo(str(github_value))
            if repo:
                return RepositoryResult(repo)
            message = f"checkver.github 值无法解析为 GitHub 仓库: {github_value}"
            logger.warning("%s", message)
            return RepositoryResult(None, message)

        for key in ("url", "github"):
            value = checkver.get(key)
            if isinstance(value, str):
                repo = _github_repo(value)
                if repo:
                    return RepositoryResult(repo)
    elif isinstance(checkver, str):
        if checkver.strip().casefold() != "github":
            message = f"字符串 checkver 值不受支持，仅支持 'github': {checkver}"
            logger.warning("%s", message)
            return RepositoryResult(None, message)

    for key in ("homepage", "url"):
        value = manifest.get(key)
        if isinstance(value, str):
            repo = _github_repo(value)
            if repo:
                return RepositoryResult(repo)

    autoupdate = manifest.get("autoupdate")
    if isinstance(autoupdate, dict):
        autoupdate_url = autoupdate.get("url")
        if isinstance(autoupdate_url, str):
            repo = _github_repo(autoupdate_url)
            if repo:
                return RepositoryResult(repo)

    if checkver is None:
        message = "manifest 缺少 checkver 字段，无法推断 GitHub 仓库"
    else:
        message = "无法从 manifest 中推断 GitHub 仓库，检查 checkver、homepage 或 URL 字段"
    logger.warning("%s", message)
    return RepositoryResult(None, message)


def scan_buckets(bucket_dir: str | Path) -> list[dict[str, Any]]:
    """扫描 bucket 下的 manifest，并返回应用摘要。"""
    root = _resolve_path(bucket_dir)
    if not root.is_dir():
        message = f"bucket 目录不存在: {root}"
        logger.error("%s", message)
        raise ReleaseError(message)

    items: list[dict[str, Any]] = []
    for path in sorted(root.glob("*.json"), key=lambda item: item.name.lower()):
        try:
            data = load_json(path)
            if not isinstance(data, dict):
                raise ReleaseError(f"manifest 顶层必须是对象: {path}")

            repository = github_repository(data)
            items.append({
                "app_name": path.stem,
                "local_version": str(data.get("version", "")),
                "has_autoupdate": bool(data.get("autoupdate")),
                "github_repo": repository.repo,
                "repo_error": repository.error,
            })
        except ReleaseError as exc:
            logger.warning("跳过无效 manifest %s: %s", path.name, exc)
    return items


def parse_manifest(file_path: str | Path) -> AppManifest:
    """读取 manifest，组装扫描条目；失败时返回 None。"""
    try:
        manifest_path = _resolve_path(file_path)
        manifest = load_json(manifest_path)
        if not isinstance(manifest, dict):
            raise ReleaseError(f"manifest 顶层必须是对象: {manifest_path}")

        url = extract_manifest_url(manifest)
        repository = github_repository(manifest)
        return AppManifest(
            version=manifest.get("version", ""),
            homepage=manifest.get("homepage", ""),
            description=manifest.get("description", ""),
            url=url,
            repo=repository.repo,
            repo_error=repository.error,
            name=extract_filename_from_url(url) or manifest.get("name", ""),
            manifest_path=str(manifest_path),
            manifest=manifest,
        )
    except (ReleaseError, TypeError, ValueError) as exc:
        logger.error("读取 manifest 失败 %s: %s", file_path, exc)
        return None

def scan_bucket_manifests(bucket_root: str) -> List[AppManifest]:
    """
    扫描 bucket 目录，读取所有 json 清单
    :param bucket_root: buckets 文件夹路径
    :return: 清单对象列表
    """
    bucket_path = Path(bucket_root)
    if not bucket_path.is_dir():
        raise ValueError(f"指定的 bucket 根目录不存在: {bucket_root}")

    manifests=[]
    for json_file in bucket_path.glob("*.json"):
        manifest = parse_manifest(json_file)
        if manifest:
            manifests.append(manifest)

    return manifests
if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    buckets_root = Path(__file__).resolve().parent.parent / "bucket"
    file_path = buckets_root / "LiveContainer.json"
    result = parse_manifest(file_path)
    if result:
        print(result)
        print(f"✅ 读取 manifest 成功: {result.version}，URL: {result.url}")
    else:
        print(f"读取 manifest 失败: {file_path}")
    ss=scan_bucket_manifests(buckets_root)

    print(f"✅ 扫描 bucket 完成，共 {len(ss)} 个清单")
    print("扫描结果:")
    for manifest in ss: 
        print(f"- {manifest.name}: version={manifest.version}, url={manifest.url}, homepage={manifest.homepage}")