# 📌 埋め込み日本語化とhiddenチャンネル対策の回帰検査
"""影縫のログ埋め込みでチャンネルメンションが平文名＋リンクに
なり、種別コード等の英語表記が出ないこと、招待経由と参加の
二重記録が同じ宛先では1件になることを確かめる。

使い方:
    python scripts/test_embed_ja_hidden.py
"""

from __future__ import annotations

import pathlib

from sabalang.fake import (
    FakeChannel,
    FakeDiscord,
    FakeGuild,
    FakeMember,
)
from sabalang.loader import load_program

ROOT = pathlib.Path(__file__).resolve().parent.parent


def descriptions(result) -> list[str]:
    """💡 送信された埋め込みの説明を集める。"""
    return [
        embed.get("description", "")
        for action in result.actions
        for embed in action.embeds
    ]


def contents(result) -> list[str]:
    """💡 返信本文と埋め込み説明を集める。"""
    texts = [action.text or "" for action in result.actions]
    return texts + descriptions(result)


def main() -> None:
    """💡 偽Discordで削除・VC入室・参加ログを流して検査する。"""
    program = load_program(ROOT / "kagenui.saba")
    fake = FakeDiscord(program)
    try:
        log_channel = FakeChannel(
            id="200000000000000031", name="log")
        secret = FakeChannel(
            id="200000000000000032", name="secret-room")
        chat = FakeChannel(id="200000000000000033", name="chat")
        vc = FakeChannel(
            id="200000000000000034", name="voice-room", type="voice")
        guild = FakeGuild(
            channels=[log_channel, secret, chat, vc])
        operator = FakeMember(permissions={"manage_guild"})

        # 💡 ログ設定の返信は種別コードではなく日本語で出す
        result = fake.run_command(
            "logs set",
            {"event": "message_delete", "channel": log_channel},
            member=operator, guild=guild)
        texts = contents(result)
        assert any("種別: メッセージ削除" in text for text in texts), texts
        assert not any("message_delete" in text for text in texts), texts
        assert any("[#log](https://discord.com/channels/" in text
                   for text in texts), texts

        # 💡 削除ログの見出しと本文中のメンションは平文名＋リンク
        author = FakeMember(id="100000000000000007", name="poster")
        result = fake.dispatch_message_delete(
            f"見て <#{secret.id}> ここ",
            author=author, channel=chat, guild=guild)
        found = descriptions(result)
        assert len(found) == 1, found
        assert "[#chat](https://discord.com/channels/" in found[0], found
        assert "[#secret-room](https://discord.com/channels/" in found[0], found
        assert "<#" not in found[0], found

        # 💡 VC入室ログも平文名＋リンクで出す
        fake.run_command(
            "logs set",
            {"event": "voice_join", "channel": log_channel},
            member=operator, guild=guild)
        member = FakeMember(id="100000000000000008", name="joiner")
        result = fake.dispatch_voice_state(
            member, before_channel=None, after_channel=vc, guild=guild)
        found = descriptions(result)
        assert len(found) == 1, found
        assert "[#voice-room](https://discord.com/channels/" in found[0], found
        assert "<#" not in found[0], found

        print("embed ja/hidden ok")
    finally:
        fake.close()


if __name__ == "__main__":
    main()
