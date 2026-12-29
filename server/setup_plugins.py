"""Install pinned upstream releases into fresh local build or server directories."""

import argparse
import hashlib
import json
import os
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

RELEASES = {
    "tide": (
        "1.1.0",
        "288717aa23f59f317cbfe575f3b92a66fa65db118000a029e28573f8e22e1fe0",
    ),
    "recall": (
        "1.0.1",
        "bacff7ceefc2319c947a4027b9c20d08a0818f7380be3ef40b965eac4cc3103b",
    ),
}
PREFIX = "astrbot_plugin_fish_"


def fetch(name, folder, offline=None):
    version, digest = RELEASES[name]
    plugin = PREFIX + name
    filename = f"{plugin}-{version}.zip"
    if offline:
        raw = (offline / filename).read_bytes()
    else:
        url = f"https://github.com/jxy1761-bit/{plugin}/releases/download/v{version}/{filename}"
        with urllib.request.urlopen(url, timeout=60) as response:
            raw = response.read()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Unexpected SHA-256 for {filename}")
    archive = folder / filename
    archive.write_bytes(raw)
    with zipfile.ZipFile(archive) as z:
        for k in z.namelist():
            if (
                not k.startswith(plugin + "/")
                or ".." in PurePosixPath(k).parts
                or "\\" in k
                or ":" in k
            ):
                raise ValueError("Unexpected archive path")
        z.extractall(folder / name)
    return folder / name / plugin


def configuration(plugin, name, persona):
    schema = json.loads((plugin / "_conf_schema.json").read_text("utf8"))
    cfg = {
        k: {field: spec.get("default") for field, spec in v["items"].items()}
        for k, v in schema.items()
    }
    cfg["binding"].update(
        enabled=True,
        owner_session="fishone:FriendMessage:owner",
        persona_id=persona,
        display_name="大肥鱼",
    )
    if name == "tide":
        cfg["binding"].update(mode="纯陪伴", inject_context=True)
        cfg["analysis"].update(
            judge_provider="deepseek/flash",
            rest_provider="deepseek/flash",
            dream_provider="deepseek/flash",
            reflect_enabled=False,
            dream_enabled=False,
        )
        cfg["memory"].update(recall_enabled=True, recall_plugin=PREFIX + "recall")
        cfg["outreach"].update(contact=False, contact_provider="deepseek/flash")
        cfg["companion"].update(companion_diary_folder="fishone/diary")
    else:
        cfg["binding"]["timezone"] = "Asia/Shanghai"
        cfg["memory"].update(save_turns=True, inject=True, details=False)
        cfg["tide"].update(enabled=True, plugin_id=PREFIX + "tide")
        cfg["tools"].update(lookup=True, notes=False, archive=False)
        cfg["embedding"].update(enabled=False, provider="fishone-vector")
    return cfg


def install(root, target, persona, offline=None):
    desktop = target == "android"
    root.mkdir(exist_ok=True, parents=True)
    if not desktop and (root / "mobile.sqlite").exists():
        raise FileExistsError("Existing service data. Do not initialize again.")
    with tempfile.TemporaryDirectory(dir=root) as work:
        moves = []
        for name in RELEASES:
            plugin = PREFIX + name
            dest = root / name if desktop else root / "plugins" / plugin
            config = root / "config" / (plugin + "_config.json")
            if dest.exists() or (not desktop and config.exists()):
                raise FileExistsError(
                    f"Refusing to replace {dest} or existing settings"
                )
            src = fetch(name, Path(work), offline)
            moves.append((src.parent if desktop else src, dest))
            if not desktop:
                temp = Path(work) / config.name
                temp.write_text(
                    json.dumps(
                        configuration(src, name, persona), ensure_ascii=False, indent=2
                    ),
                    "utf8",
                )
                moves.append((temp, config))
        for src, dest in moves:
            dest.parent.mkdir(parents=True, exist_ok=True)
            src.rename(dest)
    print("Verified and installed Tide and Recall for", target)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("target", choices=("android", "server"))
    parser.add_argument(
        "--archives", type=Path, help="Offline directory with original release ZIPs"
    )
    parser.add_argument("--persona", default=os.getenv("FISH_PERSONA_ID", "fishone"))
    args = parser.parse_args()
    root = (
        Path(__file__).resolve().parents[1] / ".local"
        if args.target == "android"
        else Path("data")
    )
    install(root, args.target, args.persona, args.archives)
