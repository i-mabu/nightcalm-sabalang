# 📌 ロール変更ログの差分表示の回帰検査
"""影縫のrole_update通知が全一覧ではなく差分だけ出すか確かめる。

使い方:
    python scripts/test_role_update_diff.py
"""

from __future__ import annotations

import pathlib

from sabalang.fake import (
    FakeChannel,
    FakeDiscord,
    FakeGuild,
    FakeMember,
    FakeRole,
)
from sabalang.loader import load_program

ROOT = pathlib.Path(__file__).resolve().parent.parent


def role(number: int, name: str) -> FakeRole:
    """💡 検査用のロールを作る。"""
    return FakeRole(id=f"600000000000000{number:03d}", name=name)


def descriptions(result) -> list[str]:
    """💡 送信された埋め込みの説明を集める。"""
    return [
        embed.get("description", "")
        for action in result.actions
        for embed in action.embeds
    ]


def main() -> None:
    """💡 偽Discordでロール付け替えを流し、通知本文を検査する。"""
    program = load_program(ROOT / "kagenui.saba")
    fake = FakeDiscord(program)
    try:
        log_channel = FakeChannel(
            id="200000000000000009", name="log")
        guild = FakeGuild(channels=[log_channel])
        operator = FakeMember(permissions={"manage_guild"})
        fake.run_command(
            "logs set",
            {"event": "role_update", "channel": log_channel},
            member=operator, guild=guild)
        common = [role(i, f"common-{i}") for i in range(1, 21)]
        before = FakeMember(
            id="100000000000000002",
            roles=common + [role(90, "夜 Black")])
        after = FakeMember(
            id="100000000000000002",
            roles=common + [role(91, "藤 Purple")])
        result = fake.dispatch_member_update(
            before, after, guild=guild)
        found = descriptions(result)
        expected = (
            "**メンバー** テスター（@tester・<@100000000000000002>）\n"
            "**追加** 藤 Purple\n"
            "**削除** 夜 Black")
        assert expected in found, (
            f"差分表示になっていません: {found}")
        assert all("common-" not in text for text in found), (
            f"変更のないロールが混ざっています: {found}")
        assert all("変更前" not in text for text in found), (
            f"全一覧表示が残っています: {found}")
        unchanged = fake.dispatch_member_update(
            after, after, guild=guild)
        assert descriptions(unchanged) == [], (
            "ロール不変でもログが出ています: "
            f"{descriptions(unchanged)}")
        print("role update diff ok")
    finally:
        fake.close()


if __name__ == "__main__":
    main()
