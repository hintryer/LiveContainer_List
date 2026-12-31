import os
import tempfile
from pathlib import Path

import requests
from tqdm import tqdm

from ipa_utils import inspect_ipa


def download_file(url: str, save_path: str) -> None:
    output_path = Path(save_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    temp_path = None
    try:
        with requests.get(url, stream=True, timeout=30) as resp:
            resp.raise_for_status()

            try:
                total_size = int(resp.headers.get("content-length", ""))
                if total_size <= 0:
                    total_size = None
            except ValueError:
                total_size = None

            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=output_path.parent,
                prefix=f".{output_path.name}.",
                suffix=".part",
                delete=False,
            ) as temp_file:
                temp_path = Path(temp_file.name)
                with tqdm(
                    total=total_size,
                    unit="B",
                    unit_scale=True,
                    unit_divisor=1024,
                    desc=str(output_path),
                ) as bar:
                    for chunk in resp.iter_content(chunk_size=64 * 1024):
                        if chunk:
                            temp_file.write(chunk)
                            bar.update(len(chunk))

        os.replace(temp_path, output_path)
        temp_path = None
    finally:
        if temp_path is not None:
            try:
                temp_path.unlink()
            except FileNotFoundError:
                pass

    print(f"\n✅ 下载完成：{save_path}")

def main() -> None:
    info, icon_path = inspect_ipa("./swipt.ipa")
    app_name = info.get("CFBundleDisplayName") or info.get("CFBundleName") or "未知应用"
    print(f"Bundle ID: {info.get('CFBundleIdentifier', '未知')}")
    print(f"Version: {info.get('CFBundleShortVersionString', '未知')}")
    print(f"Icon: {icon_path or '未找到'}")


if __name__ == "__main__":
    main()
