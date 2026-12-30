from __future__ import annotations

import argparse
import os
import re
from collections.abc import Iterable, Sequence
from typing import Any

from github import Auth, Github

def pick_release_by_asset_url(
    releases: Iterable[Any], url_template: str
) -> tuple[Any | None, Any | None]:
    """根据下载 URL 或资产文件名匹配 release 和 asset。"""
    template = url_template.strip()
    if not template:
        return None, None

    template_lower = template.lower()
    for release in releases:
        for asset in release.assets:
            download_url = str(asset.browser_download_url)
            asset_name = str(asset.name)
            if (
                download_url == template
                or download_url.lower() in template_lower
                or asset_name.lower() in template_lower
            ):
                return release, asset
    return None, None


def pick_release(
    repo_name: str,
    url: str,
    token: str | None = None,
) -> tuple[Any | None, Any | None, Any | None]:
    """根据清单中的版本和下载 URL，匹配 GitHub release 与 asset。"""
    repo_name = repo_name.strip()
    if not repo_name:
        raise ValueError("仓库名称不能为空，应使用 owner/repo 格式")

    effective_token = (token or os.getenv("GITHUB_TOKEN") or "").strip()
    github = Github(
        auth=Auth.Token(effective_token) if effective_token else None,
        per_page=100,
    )

    try:
        repository = github.get_repo(repo_name)
        releases = list(repository.get_releases())
        asset_release, asset = pick_release_by_asset_url(releases, url)
        asset_updated_at = None
        if asset:
            asset_updated_at = asset.updated_at
            print("✅ 模板匹配资产：", asset.browser_download_url)
            print(f"📌 asset 更新时间：{asset_updated_at}")
        else:
            print("⚠️ 没有找到匹配 URL 的资产")
        return asset_release, asset, asset_updated_at
    except Exception as exc:
        raise RuntimeError(f"匹配 GitHub Release 失败: {exc}") from exc
    finally:
        github.close()

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="匹配清单信息与 GitHub Release")
    parser.add_argument("repo", help="仓库名称，例如 owner/repo")
    parser.add_argument("version", help="清单中的版本号")
    parser.add_argument("url", help="清单中的下载 URL 或 URL 模板")
    parser.add_argument(
        "--token",
        help="GitHub Token；也可通过 GITHUB_TOKEN 环境变量提供",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        pick_release(args.repo, args.url, args.token)
    except Exception as exc:
        print(f"❌ 匹配失败：{exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())