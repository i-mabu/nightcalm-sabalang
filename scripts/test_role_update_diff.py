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


def embeds(result) -> list[dict]:
    """💡 送信された埋め込みを集める。"""
    return [
        embed
        for action in result.actions
        for embed in action.embeds
    ]


def descriptions(result) -> list[str]:
    """💡 送信された埋め込みの説明を集める。"""
    return [embed.get("description", "") for embed in embeds(result)]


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
        found = embeds(result)
        assert len(found) == 1, f"ログが1件ではありません: {found}"
        embed = found[0]
        assert embed.get("title") == (
            "🏷️ ロールが変更されました（追加1件・削除1件）"), embed
        assert embed.get("description") == (
            "<@100000000000000002>（@tester）"), embed
        fields = {
            field.get("name"): field.get("value")
            for field in embed.get("fields", [])}
        assert fields.get("追加（1件）") == (
            "<@&600000000000000091>"), embed
        assert fields.get("削除（1件）") == (
            "<@&600000000000000090>"), embed
        assert "common-" not in str(embed), (
            f"変更のないロールが混ざっています: {embed}")
        assert "変更前" not in str(embed), (
            f"全一覧表示が残っています: {embed}")
        # 💡 追加のみ・削除のみも同じサンプル形式で色と見出しが変わる
        added_only = fake.dispatch_member_update(
            before, FakeMember(
                id="100000000000000002",
                roles=common + [role(90, "夜 Black"),
                                role(91, "藤 Purple")]),
            guild=guild)
        added_embed = embeds(added_only)[0]
        assert added_embed.get("title") == (
            "🏷️ ロールが追加されました（1件）"), added_embed
        assert str(added_embed.get("color")) in (
            "#57F287", "5763719"), added_embed
        # 💡 追加のみは空白フィールド名の余白を出さず、説明へ直接並べる
        assert not added_embed.get("fields"), added_embed
        assert added_embed.get("description") == (
            "<@100000000000000002>（@tester）\n"
            "<@&600000000000000091>"), added_embed
        assert "\u200b" not in str(added_embed), added_embed
        removed_only = fake.dispatch_member_update(
            after, FakeMember(
                id="100000000000000002", roles=common),
            guild=guild)
        removed_embed = embeds(removed_only)[0]
        assert removed_embed.get("title") == (
            "🏷️ ロールが外れました（1件）"), removed_embed
        assert str(removed_embed.get("color")) in (
            "#ED4245", "15548997"), removed_embed
        assert not removed_embed.get("fields"), removed_embed
        assert removed_embed.get("description") == (
            "<@100000000000000002>（@tester）\n"
            "<@&600000000000000091>"), removed_embed
        assert "\u200b" not in str(removed_embed), removed_embed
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
