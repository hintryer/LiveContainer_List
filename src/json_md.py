from pathlib import Path
from manifest_loader import scan_bucket_manifests
from githubapi import pick_release
from api import download_file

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

def list_md(manifest):
    '''生成 Markdown 表格行'''
    name_val = manifest.name or Path(manifest.manifest_path).stem
    homepage_val = manifest.homepage or ""
    version_val = manifest.version or ""
    url_val = manifest.url or ""
    update_date = manifest.updated_at or ""
    if url_val:
        download_file_path = Path(url_val)
        download_file_name = download_file_path.name

    row = f"| {name_val} | {version_val} | {homepage_val} | {url_val} | {update_date} |"
    return row

def list(manifest):
    '''生成清单信息'''
    name_val = manifest.name or Path(manifest.manifest_path).stem
    homepage_val = manifest.homepage or ""
    version_val = manifest.version or ""
    url_val = manifest.url or ""
    update_date = manifest.updated_at or ""
    return {
        "name": name_val,
        "version": version_val,
        "homepage": homepage_val,
        "url": url_val,
        "updated_at": update_date,
    }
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