# 📌 コマンド統合の回帰検査
"""統合後のコマンド構成と権限の維持を確かめる。

使い方:
    python scripts/test_merged_commands.py
"""

from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent


def top_commands(name: str) -> set[str]:
    """💡 トップレベルコマンド名を集める。"""
    text = (ROOT / name).read_text(encoding="utf-8")
    return set(re.findall(r"^command(?:_group)? ([\w-]+) \{", text, re.M))


def main() -> None:
    """💡 統合対象の不在・新構成・件数・権限を確認する。"""
    seito = top_commands("seito.saba")
    assert "recruit" in seito
    assert not (seito & {"recruit-panel", "recruit-route"})
    assert len(seito) == 10, sorted(seito)
    seito_text = (ROOT / "seito.saba").read_text(encoding="utf-8")
    for needle in ("command create {", "command panel {",
                   "command_group route {"):
        assert needle in seito_text, needle

    kagenui = top_commands("kagenui.saba")
    assert "ops" in kagenui
    assert not (kagenui & {"welcome", "goodbye"})
    assert len(kagenui) == 6, sorted(kagenui)
    kagenui_text = (ROOT / "kagenui.saba").read_text(encoding="utf-8")
    for needle in ("command welcome-channel {", "command welcome-disable {",
                   "command goodbye-channel {", "command goodbye-disable {"):
        assert needle in kagenui_text, needle
    # 💡 送信先・無効化は近侍・月主（rank 4）、文面変更は夜司以上（rank 2）
    for cmd in ("welcome-channel", "welcome-disable",
                "goodbye-channel", "goodbye-disable"):
        block = re.search(
            r"  command " + cmd + r" \{.*?\n  \}\n", kagenui_text, re.S)
        assert block and "rank_denied(4)" in block.group(0), cmd
    for cmd in ("welcome", "goodbye"):
        block = re.search(
            r"  command " + cmd + r" \{.*?\n  \}\n", kagenui_text, re.S)
        assert block and "rank_denied(2)" in block.group(0), cmd

    for name in ("kotonoha.saba", "tsumugikoto.saba"):
        cmds = top_commands(name)
        assert "config" in cmds and "guild-config" not in cmds
        assert len(cmds) == 7, sorted(cmds)
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "command_group user {" in text
        assert "command_group guild {" in text
        # 💡 サーバー設定の権限（夜衛以上表示・夜司以上変更）は維持する
        assert "staff_rank() < 1" in text and "staff_rank() < 2" in text

    assert len(top_commands("tsuyu.saba")) == 1
    print("merged commands: seito 10, kagenui 6, kotonoha/tsumugikoto 7, "
          "tsuyu 1 (total 31)")


if __name__ == "__main__":
    main()
