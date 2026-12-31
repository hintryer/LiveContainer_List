"""Helpers for reading metadata and icons from IPA archives."""

import os
import plistlib
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Mapping


def read_ipa_info(archive: zipfile.ZipFile) -> dict[str, Any]:
    """Read the main app's Info.plist from an open IPA archive."""
    for name in archive.namelist():
        parts = PurePosixPath(name).parts
        if (
            len(parts) == 3
            and parts[0] == "Payload"
            and parts[1].endswith(".app")
            and parts[2] == "Info.plist"
        ):
            info = plistlib.loads(archive.read(name))
            if isinstance(info, dict):
                return info
            raise ValueError(f"Invalid Info.plist in IPA: {name}")

    raise ValueError("IPA 中未找到 Payload/*.app/Info.plist")


def extract_icon(
    archive: zipfile.ZipFile, info: Mapping[str, Any]
) -> str | None:
    """Return the best matching icon path inside an open IPA archive."""
    names = archive.namelist()
    preferred: list[str] = []

    icons = info.get("CFBundleIcons", {})
    primary = icons.get("CFBundlePrimaryIcon", {}) if isinstance(icons, dict) else {}
    if isinstance(primary, dict):
        icon_files = primary.get("CFBundleIconFiles", [])
        if isinstance(icon_files, list):
            preferred.extend(item for item in icon_files if isinstance(item, str))

    icon_files = info.get("CFBundleIconFiles", [])
    if isinstance(icon_files, list):
        preferred.extend(item for item in icon_files if isinstance(item, str))

    for base in preferred:
        base = base.lower()
        for name in names:
            filename = PurePosixPath(name).name.lower()
            if filename.endswith((".png", ".jpg", ".jpeg")) and base in filename:
                return name

    candidates = [
        name
        for name in names
        if ".app/" in name.lower()
        and name.lower().endswith(".png")
        and any(token in PurePosixPath(name).name.lower() for token in ("icon", "app"))
    ]
    if not candidates:
        return None

    return max(candidates, key=lambda name: archive.getinfo(name).file_size)


def inspect_ipa(ipa_path: str | Path) -> tuple[dict[str, Any], str | None]:
    """Read an IPA's app metadata and selected icon path."""
    with zipfile.ZipFile(ipa_path) as archive:
        info = read_ipa_info(archive)
        icon_path = extract_icon(archive, info)
    return info, icon_path