# 📌 スレッド作成ログの親チャンネル名表示の回帰検査
"""影縫のthread_create通知が親チャンネル名を表示するか確かめる。

使い方:
    python scripts/test_thread_parent_name.py
"""

from __future__ import annotations

import pathlib

from sabalang.fake import (
    FakeChannel,
    FakeDiscord,
    FakeGuild,
    FakeMember,
    FakeThread,
)
from sabalang.loader import load_program

ROOT = pathlib.Path(__file__).resolve().parent.parent


def main() -> None:
    """💡 偽Discordでスレッド作成を流し、通知本文を検査する。"""
    program = load_program(ROOT / "kagenui.saba")
    fake = FakeDiscord(program)
    try:
        parent = FakeChannel(
            id="200000000000000002", name="general")
        log_channel = FakeChannel(
            id="200000000000000009", name="log")
        guild = FakeGuild(channels=[parent, log_channel])
        member = FakeMember(permissions={"manage_guild"})
        fake.run_command(
            "logs set",
            {"event": "thread", "channel": log_channel},
            member=member, guild=guild)
        thread = FakeThread(
            name="new-thread", guild=guild, parent=parent)
        # 💡 実Discordではカテゴリー無し親のスレッドはcategory_idが空です
        # 💡 （偽Discordは既定で親チャンネルをcategoryへ入れるため戻します）
        thread.category = None
        result = fake.dispatch_thread_create(thread, guild=guild)
        descriptions = [
            embed.get("description", "")
            for action in result.actions
            for embed in action.embeds
        ]
        expected = ("**スレッド** new-thread（<#200000000000000001>）\n"
                    "**親チャンネル** general（<#200000000000000002>）")
        assert expected in descriptions, (
            f"親チャンネル名が表示されていません: {descriptions}")
        print("thread parent name ok")
    finally:
        fake.close()


if __name__ == "__main__":
    main()
