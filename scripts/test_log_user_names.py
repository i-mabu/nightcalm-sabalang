# 📌 ログのユーザー名・チャンネル名平文併記の回帰検査
"""影縫のログでメンションが解決されなくても投稿者・チャンネルが
名前で分かり、本文と補足が見分けられるか確かめる。
スクリーンショット再現: 投稿者が生の<@id>表記だけになり、
本文中のチャンネルメンションと補足の区別が付かなかった形。

使い方:
    python scripts/test_log_user_names.py
"""

from __future__ import annotations

import pathlib

from sabalang.fake import (
    FakeChannel,
    FakeDiscord,
    FakeGuild,
    FakeMember,
    FakeMessage,
    FakeRole,
)
from sabalang.loader import load_program

ROOT = pathlib.Path(__file__).resolve().parent.parent

from bot_source import read_bot_source


def descriptions(result) -> list[str]:
    """💡 送信された埋め込みの説明を集める。"""
    return [
        embed.get("description", "")
        for action in result.actions
        for embed in action.embeds
    ]


def main() -> None:
    """💡 削除ログの名前表示と本文・補足の切り分けを検査する。"""
    # 💡 静的検査: ログ送信文面にメンション単独表示が残っていないこと
    source = read_bot_source("kagenui.saba")
    for line in source.splitlines():
        if "send_log" in line:
            assert ".mention}" not in line, (
                f"メンション単独のログ文面があります: {line.strip()}")
    # 💡 招待者はIDから名前を引く形になっていること
    assert source.count("user_id_label(") >= 3, (
        "招待者の名前解決が入っていません")

    program = load_program(ROOT / "kagenui.saba")
    fake = FakeDiscord(program)
    try:
        log_channel = FakeChannel(
            id="200000000000000009", name="削除録")
        channel = FakeChannel(
            id="200000000000000010", name="月見・壱")
        mentioned_channel = FakeChannel(
            id="200000000000000011", name="宵語り")
        guild = FakeGuild(
            channels=[log_channel, channel, mentioned_channel])
        operator = FakeMember(
            id="100000000000000001", name="operator",
            display_name="運営", permissions={"manage_guild"})
        fake.run_command(
            "logs set",
            {"event": "message_delete", "channel": log_channel},
            member=operator, guild=guild)
        author = FakeMember(
            id="100000000000000002", name="tukineko_zetto",
            display_name="🌙月猫ぜっと🐈‍⬛")

        # 💡 スクリーンショット再現: 本文にチャンネルメンションを含む削除
        message = FakeMessage(
            content="書けたら [#宵語り](https://example.com/ch) で挨拶してね",
            author=author, channel=channel, guild=guild,
            deleted=True, channel_mentions=[mentioned_channel],
            role_mentions=[FakeRole(
                id="600000000000000001", name="旅人")],
            mentions=[operator])
        result = fake.dispatch_event(
            "message_delete",
            {"message": message, "author": author,
             "member": author, "channel": channel, "guild": guild},
            member=author, guild=guild)
        found = descriptions(result)
        assert len(found) == 1, f"削除ログが出ていません: {found}"
        text = found[0]
        lines = text.splitlines()
        # 💡 投稿者は表示名・ユーザー名・メンションの順で名前が先に読める
        assert lines[0] == (
            "**投稿者** 🌙月猫ぜっと🐈‍⬛"
            "（@tukineko\\_zetto・<@100000000000000002>）"), text
        assert lines[1] == (
            "**チャンネル** 月見・壱（<#200000000000000010>）"), text
        assert lines[2].startswith("**投稿時刻** "), text
        assert "（日本時間）" in lines[2], text
        # 💡 本文は引用ブロックで、補足とは空行と見出しで分かれる
        assert lines[3] == "**本文**", text
        assert lines[4].startswith("> 書けたら [#宵語り]"), text
        assert lines[5] == "", text
        assert lines[6] == "**補足**", text
        supplement = "\n".join(lines[7:])
        assert (
            "**チャンネルメンション** 宵語り"
            "（<#200000000000000011>）" in supplement), text
        assert "**ロールメンション** 旅人" in supplement, text
        assert (
            "**メンション** 運営"
            "（@operator・<@100000000000000001>）" in supplement), text
        assert "チャンネルメンション 1件" not in text, text

        # 💡 名前が取れない投稿者は退会済み等の可能性を明記する
        unknown = FakeMember(
            id="100000000000000003", name="", display_name="")
        result = fake.dispatch_message_delete(
            "名前不明の投稿", author=unknown, channel=channel,
            guild=guild)
        found = descriptions(result)
        assert len(found) == 1, found
        assert found[0].splitlines()[0] == (
            "**投稿者** 名前不明のユーザー（退会済み等の可能性）"
            "（<@100000000000000003>）"), found[0]

        # 💡 表示名とユーザー名が同じなら重ねて出さない
        same = FakeMember(
            id="100000000000000004", name="same-name",
            display_name="same-name")
        result = fake.dispatch_message_delete(
            "同名の投稿", author=same, channel=channel, guild=guild)
        found = descriptions(result)
        assert found[0].splitlines()[0] == (
            "**投稿者** same-name（<@100000000000000004>）"), found[0]

        print("log user names ok")
    finally:
        fake.close()


if __name__ == "__main__":
    main()
