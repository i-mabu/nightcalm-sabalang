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
        owner = FakeMember(id="100000000000000007")
        thread = FakeThread(
            name="new-thread", guild=guild, parent=parent,
            owner=owner)
        # 💡 実Discordではカテゴリー無し親のスレッドはcategory_idが空です
        # 💡 （偽Discordは既定で親チャンネルをcategoryへ入れるため戻します）
        thread.category = None
        result = fake.dispatch_thread_create(thread, guild=guild)
        found = [
            embed
            for action in result.actions
            for embed in action.embeds
        ]
        assert len(found) == 1, f"ログが1件ではありません: {found}"
        embed = found[0]
        assert embed.get("title") == "🧵 新しいスレッドができました", embed
        fields = {
            field.get("name"): field.get("value")
            for field in embed.get("fields", [])}
        assert fields.get("スレッド") == "<#200000000000000001>", embed
        assert fields.get("場所") == "<#200000000000000002>", embed
        # 💡 作った人は表示名＋メンションで出す（名前変更後も辿れる形）
        # 💡 作った人はメンション（表示名へ展開）＋ハンドルで出す
        assert "<@100000000000000007>" in fields.get("作った人", ""), embed
        assert "@tester" in fields.get("作った人", ""), embed
        print("thread parent name ok")
    finally:
        fake.close()


if __name__ == "__main__":
    main()
