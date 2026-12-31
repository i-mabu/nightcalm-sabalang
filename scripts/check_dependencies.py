# 📌 本体版・ロック・READMEの一致検査（ずれ・空回りをCIで止める）
"""SabaLang本体の固定と requirements.lock.txt の一致を検査する。

使い方:
    python scripts/check_dependencies.py              # 宣言同士の一致
    python scripts/check_dependencies.py --installed  # 実体とも一致
"""

from __future__ import annotations

import argparse
import importlib.metadata
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
# 💡 ロックが空・極端に少ない場合は空回りとして失敗させる
MIN_LOCK_ENTRIES = 10
# 💡 導入済み検査で対象外にする土台パッケージ
INSTALLED_IGNORED = {"pip", "setuptools", "wheel"}


def normalize(name: str) -> str:
    """パッケージ名を比較用にそろえる。"""
    return re.sub(r"[-_.]+", "-", name).lower()


def parse_lock(text: str) -> tuple[str, dict[str, str]]:
    """本体はコミット固定、他は == 固定であることを確かめる。"""
    ref = ""
    entries: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        direct = re.fullmatch(
            r"sabalang(?:\[[^\]]+\])?\s*@\s*"
            # 💡 本体は組織sabalangへ移管済み。旧組織表記も戻し用に許す
            r"git\+https://github\.com/(?:sabalang|i-mabu)/sabalang\.git@"
            r"([0-9a-f]{40})", line)
        if direct:
            ref = direct.group(1)
            continue
        match = re.fullmatch(
            r"([A-Za-z0-9_.-]+)==([^\s;]+)(?:\s*;.*)?", line)
        if not match:
            raise SystemExit(f"ロックに固定でない行があります: {line}")
        entries[normalize(match.group(1))] = match.group(2)
    if not ref:
        raise SystemExit(
            "ロックの本体参照がコミット固定になっていません")
    if len(entries) < MIN_LOCK_ENTRIES:
        raise SystemExit(
            f"ロックの件数が少なすぎます: {len(entries)}件"
            f"（最低{MIN_LOCK_ENTRIES}件）")
    return ref, entries


def check_installed(version: str, lock: dict[str, str]) -> None:
    """導入済みの本体版と依存がロックどおりか確かめる。"""
    installed = {
        normalize(dist.metadata["Name"]): dist.version
        for dist in importlib.metadata.distributions()
        if dist.metadata["Name"]
    }
    expected = version.lstrip("v")
    if installed.get("sabalang") != expected:
        raise SystemExit(
            f"導入済み本体が固定版と違います: "
            f"{installed.get('sabalang')} != {expected}")
    for name, pinned in lock.items():
        # 💡 環境条件で入らないもの（tzdata等）は未導入を許す
        if name in installed and installed[name] != pinned:
            raise SystemExit(
                f"導入済みがロックと違います: {name} "
                f"{installed[name]} != {pinned}")
    extra = sorted(
        name for name in installed
        if name not in lock and name not in INSTALLED_IGNORED
        and name != "sabalang")
    if extra:
        raise SystemExit(
            "ロックに無いパッケージが入っています: " + ", ".join(extra))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--installed", action="store_true",
        help="導入済みパッケージとも一致を検査する")
    args = parser.parse_args()
    version = (ROOT / "sabalang-version.txt").read_text(
        "utf-8").strip()
    if not re.fullmatch(r"v\d+\.\d+\.\d+", version):
        raise SystemExit(f"本体版の形式が不正です: {version}")
    ref, lock = parse_lock(
        (ROOT / "requirements.lock.txt").read_text("utf-8"))
    # 💡 READMEの版表記が固定版とずれたら止める
    for readme in ("README.md", "README.ja.md"):
        if version not in (ROOT / readme).read_text("utf-8"):
            raise SystemExit(
                f"{readme}に固定版{version}の表記がありません")
    # 💡 CI側に別の固定を書かせない（正本はロックと版ファイル）
    ci = (ROOT / ".github/workflows/ci.yml").read_text("utf-8")
    if "sabalang.git@" in ci:
        raise SystemExit(
            "CIに本体参照の直書きがあります（ロックへ寄せてください）")
    if "requirements.lock.txt" not in ci:
        raise SystemExit("CIがロックを使っていません")
    if args.installed:
        check_installed(version, lock)
    print(f"dependencies ok: sabalang {version}@{ref[:7]}, "
          f"lock {len(lock)}件")
    return 0


if __name__ == "__main__":
    sys.exit(main())
