from pathlib import Path
from manifest_loader import scan_bucket_manifests,AppManifest
from githubapi import pick_release
from api import download_file
from ipa_utils import inspect_ipa

out_file = Path("软件清单.md")

def new_manifest_list(bucket_root="./bucket"):
    '''扫描 bucket 文件夹下的所有清单文件，并尝试获取每个清单对应的 GitHub release 更新时间。'''
    manifest_list = scan_bucket_manifests(bucket_root)
    for item in manifest_list:
        item.updated_at = item.manifest.get("updated_at") or ""
        if not item.repo:
            print(f"⚠️ 跳过 {item.name}：无法识别 GitHub 仓库")
            continue

        try:
            result = pick_release(item.repo, item.url)
        except (RuntimeError, ValueError) as exc:
            print(f"⚠️ 获取 {item.name} 更新时间失败：{exc}")
            continue

        if result.asset_updated_at:
            item.updated_at = result.asset_updated_at
    return manifest_list

def list_md(manifest: AppManifest):
    '''生成 Markdown 表格行'''
    name_val = Path(manifest.manifest_path).stem
    homepage_val = manifest.homepage or ""
    version_val = manifest.version or ""
    url_val = manifest.url or ""
    update_date = manifest.updated_at or ""
    if homepage_val:
        homepage_val = f"[主页]({homepage_val})"
    if url_val:
        url_val = f"[下载]({url_val})"
    row = f"| {name_val} | {version_val} | {homepage_val} | {url_val} | {update_date} |"
    return row

def list(manifest: AppManifest):
    '''生成清单信息'''
    name_val = manifest.name or Path(manifest.manifest_path).stem
    homepage_val = manifest.homepage or ""
    version_val = manifest.version or ""
    url_val = manifest.url or ""
    update_date = manifest.updated_at or ""
    name = Path(manifest.manifest_path).name
    save_path = f"./ipa/{name}"
    download_file(url_val, save_path)
    info, icon_path = inspect_ipa("./swipt.ipa")
    app_name = info.get("CFBundleDisplayName") or info.get("CFBundleName") or "未知应用"
    print(f"Bundle ID: {info.get('CFBundleIdentifier', '未知')}")
    print(f"Version: {info.get('CFBundleShortVersionString', '未知')}")
    print(f"Icon: {icon_path or '未找到'}")
    
def json_md(md_out=out_file):
    md_lines = ["# 软件清单", "", "| 名称 | 版本 | 主页 | 下载 | 更新日期 |", "| ---- | ---- | ---- | ---- | -------- |"]
    count = 0
    # 获取文件列表 + 字母排序（不区分大小写）
    manifest_list = new_manifest_list()
    for manifest in manifest_list:
        row = list_md(manifest)
        md_lines.append(row)
        count += 1
    with open(md_out, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines) + "\n")
    print(f"\n✅完成，共 {count} 条记录")

if __name__ == "__main__":
    json_md()