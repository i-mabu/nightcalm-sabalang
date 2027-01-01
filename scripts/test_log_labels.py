# 📌 全ログ報種のラベル切り分けの回帰検査
"""影縫の全ログ報種で、メンバー・チャンネル・対象・理由などが
ラベルで切り分けられて読める形か確かめる。偽Discordで流せる
報種は実表示を検査し、招待経由など流しにくい報種は
送信文面そのものにラベルがあるか静的に検査する。

使い方:
    python scripts/test_log_labels.py
"""

from __future__ import annotations

import pathlib
import re

from sabalang.fake import (
    FakeChannel,
    FakeDiscord,
    FakeGuild,
    FakeInvite,
    FakeMember,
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
    """💡 全報種の表示がラベル切り分けになっているか検査する。"""
    # 💡 静的検査: send_log系の全送信文面に太字ラベルがあること
    source = read_bot_source("kagenui.saba")
    sends = re.findall(
        r'send_log(?:_to)?\("[a-z_]+"[^)]*?"((?:[^"\\]|\\.)*)"',
        source)
    sends += re.findall(
        r'send_log_to\([^,]+, "((?:[^"\\]|\\.)*)"', source)
    assert len(sends) >= 17, f"ログ送信箇所が少なすぎます: {len(sends)}"
    for text in sends:
        if text.startswith("{") or text.strip("\\n ") == "":
            continue
        assert "**" in text, f"ラベルなしのログ文面があります: {text}"

    program = load_program(ROOT / "kagenui.saba")
    fake = FakeDiscord(program)
    try:
        log_channel = FakeChannel(
            id="200000000000000009", name="log")
        chat = FakeChannel(id="200000000000000010", name="chat")
        vc = FakeChannel(
            id="200000000000000011", name="vc-room", type="voice")
        guild = FakeGuild(channels=[log_channel, chat, vc])
        operator = FakeMember(
            id="100000000000000001", name="operator",
            permissions={"manage_guild"})
        member = FakeMember(id="100000000000000002", name="member-a")
        for event in (
                "member_join", "member_leave", "voice_join",
                "voice_leave", "invite_create", "message_delete",
                "blacklist_add", "blacklist_remove",
                "sticky_set", "sticky_remove", "autorole_refused"):
            fake.run_command(
                "logs set",
                {"event": event, "channel": log_channel},
                member=operator, guild=guild)

        # 💡 メンバー参加・退出
        found = descriptions(fake.dispatch_member_join(
            member, guild=guild))
        assert any(
            text.startswith("**メンバー** <@100000000000000002>（@member-a）")
            for text in found), found
        found = descriptions(fake.dispatch_member_leave(
            member, guild=guild))
        assert any("**メンバー** <@100000000000000002>（@member-a）" in text for text in found), found

        # 💡 VC入室・退出
        join_result = fake.dispatch_voice_state(
            member, before_channel=None, after_channel=vc,
            guild=guild)
        join_embeds = [
            embed for action in join_result.actions
            for embed in action.embeds]
        assert any(
            "**メンバー**" in embed.get("description", "")
            and "**チャンネル** <#200000000000000011>" in embed.get("description", "")
            and embed.get("color") == 0x2ECC71
            for embed in join_embeds), join_embeds
        leave_result = fake.dispatch_voice_state(
            member, before_channel=vc, after_channel=None,
            guild=guild)
        leave_embeds = [
            embed for action in leave_result.actions
            for embed in action.embeds]
        assert any(
            "**メンバー**" in embed.get("description", "")
            and "**チャンネル** <#200000000000000011>" in embed.get("description", "")
            and embed.get("color") == 0xED4245
            for embed in leave_embeds), leave_embeds

        # 💡 削除済みVCは (# 不明) を出さず名前だけ残す
        deleted_vc = FakeChannel(
            id="200000000000000099", name="月見・壱", type="voice")
        found = descriptions(fake.dispatch_voice_state(
            member, before_channel=deleted_vc, after_channel=None,
            guild=guild))
        assert any(
            "**チャンネル** 月見・壱" in text
            and "<#200000000000000099>" not in text
            and "不明" not in text
            for text in found), found

        # 💡 招待リンク作成（コードはチャンネルと分けて出す）
        invite = FakeInvite(code="abc123", channel=chat, guild=guild)
        found = descriptions(fake.dispatch_invite_create(
            invite, guild=guild))
        assert any(
            "**チャンネル** <#200000000000000010>" in text
            and "**コード** abc123" in text
            for text in found), found

        # 💡 一括削除
        found = descriptions(fake.dispatch_message_bulk_delete(
            3, channel=chat, guild=guild))
        assert any(
            "**チャンネル** <#200000000000000010>" in text
            and "**件数** 3件" in text
            for text in found), found

        # 💡 ブラックリスト追加・解除（対象・実行者・理由を分ける）
        found = descriptions(fake.run_command(
            "blacklist add",
            {"user": member, "reason": "検査のため"},
            member=operator, guild=guild))
        assert any(
            "**対象** <@100000000000000002>（@member-a）" in text
            and "**実行者** <@100000000000000001>（@operator）" in text
            and "**理由** 検査のため" in text
            for text in found), found
        # 💡 対象が参加すると自動ロール拒否もラベル付きで出る
        found = descriptions(fake.dispatch_member_join(
            member, guild=guild))
        assert any(
            "**メンバー**" in text and "**理由**" in text
            for text in found), found
        found = descriptions(fake.run_command(
            "blacklist remove", {"user": member},
            member=operator, guild=guild))
        assert any(
            "**対象** <@100000000000000002>（@member-a）" in text
            and "**実行者** <@100000000000000001>（@operator）" in text
            for text in found), found

        # 💡 固定メッセージ設定・解除
        found = descriptions(fake.run_command(
            "sticky set",
            {"channel": chat, "message": "固定文です"},
            member=operator, guild=guild))
        assert any(
            "**チャンネル** <#200000000000000010>" in text
            and "**実行者** <@100000000000000001>（@operator）" in text
            for text in found), found
        found = descriptions(fake.run_command(
            "sticky remove", {"channel": chat},
            member=operator, guild=guild))
        assert any(
            "**チャンネル** <#200000000000000010>" in text
            and "**実行者** <@100000000000000001>（@operator）" in text
            for text in found), found

        print("log labels ok")
    finally:
        fake.close()


if __name__ == "__main__":
    main()
