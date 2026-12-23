# LiveContainer List

LiveContainer List 是一个用于收集和整理 iOS/iPadOS 应用及相关工具发布信息的仓库。项目通过 JSON 清单记录软件版本、上游主页、下载地址和更新时间，并提供便于浏览的 Markdown 清单，以及可供 SideInstall 使用的应用源数据。

仓库主要负责汇总上游发布信息和整理下载入口；应用及工具由各自的开发者维护。部分 IPA 为未签名版本，安装前请确认设备兼容性，并使用适合的侧载与签名工具。

## 仓库结构

- `bucket/`：每个应用或工具对应的 JSON 清单，保存版本、主页、下载链接等信息。
- `src/scoop.py`：检查 GitHub Release，并按清单规则更新对应的软件信息。
- `src/json_md.py`：从 `bucket/` 生成 Markdown 软件清单 `List.md`。
- `src/build_source.py`：读取 IPA 清单、提取应用信息和图标，并生成 SideInstall 源文件 `list.json`。
- `assets/icons/`：软件图标资源。
- `requirements.txt`：Python 脚本所需依赖。

## 生成清单

在仓库根目录安装依赖后，可运行以下脚本：

```powershell
python -m pip install -r requirements.txt
python src/json_md.py
python src/build_source.py
```

`json_md.py` 会更新 `List.md`；`build_source.py` 会下载清单中的 IPA 以读取应用元数据，并在仓库根目录生成 `list.json`。IPA 文件可能较大，运行时间取决于网络与文件大小。

## 软件清单

将以下链接复制到LiveContainer 源中

```json
https://raw.githubusercontent.com/hintryer/LiveContainer_List/refs/heads/main/list.json
```
