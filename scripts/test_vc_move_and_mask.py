# 📌 VC移動ログ両側送信と秘匿マスキングの回帰検査
"""影縫のVC移動が入室側・退出側の両方へ出ることと、
削除・編集ログの抜粋で秘匿らしい文字列が伏せられ、
通常文がそのまま読めることを確かめる。

使い方:
    python scripts/test_vc_move_and_mask.py
"""

from __future__ import annotations

import pathlib

from sabalang.fake import (
    FakeChannel,
    FakeDiscord,
    FakeGuild,
    FakeMember,
    FakeMessage,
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


def main() -> None:
    """💡 偽DiscordでVC移動・削除・編集を流して検査する。"""
    program = load_program(ROOT / "kagenui.saba")
    fake = FakeDiscord(program)
    try:
        join_log = FakeChannel(
            id="200000000000000021", name="join-log")
        leave_log = FakeChannel(
            id="200000000000000022", name="leave-log")
        chat = FakeChannel(id="200000000000000023", name="chat")
        genre_a = FakeChannel(
            id="200000000000000024", name="genre-a", type="category")
        genre_b = FakeChannel(
            id="200000000000000025", name="genre-b", type="category")
        vc_a = FakeChannel(
            id="200000000000000026", name="vc-a", type="voice",
            category=genre_a)
        vc_b = FakeChannel(
            id="200000000000000027", name="vc-b", type="voice",
            category=genre_b)
        guild = FakeGuild(channels=[
            join_log, leave_log, chat, genre_a, genre_b, vc_a, vc_b])
        operator = FakeMember(permissions={"manage_guild"})
        for event, target, category in (
                ("voice_category_join", join_log, genre_b),
                ("voice_category_leave", leave_log, genre_a)):
            fake.run_command(
                "logs set",
                {"event": event, "channel": target,
                 "target_id": category.id},
                member=operator, guild=guild)
        member = FakeMember(id="100000000000000003", name="mover")

        # 💡 移動は入室側・退出側の両方へ、相手側が分かる形で出る
        result = fake.dispatch_voice_state(
            member, before_channel=vc_a, after_channel=vc_b,
            guild=guild)
        move_embeds = [
            embed for action in result.actions
            for embed in action.embeds]
        assert len(move_embeds) == 2, f"VC移動ログが2件ではありません: {move_embeds}"
        for embed in move_embeds:
            text = embed.get("description", "")
            assert embed.get("color") == 0x3498DB, embed
            assert "記録側" not in text, text
            assert "<#200000000000000026>" in text, text
            assert "<#200000000000000027>" in text, text

        # 💡 同じジャンル内の移動は送信先が同じため1件だけにする
        vc_a2 = FakeChannel(
            id="200000000000000028", name="vc-a2", type="voice",
            category=genre_a)
        guild.channels.append(vc_a2)
        fake.run_command(
            "logs set",
            {"event": "voice_category_join", "channel": leave_log,
             "target_id": genre_a.id},
            member=operator, guild=guild)
        result = fake.dispatch_voice_state(
            member, before_channel=vc_a, after_channel=vc_a2,
            guild=guild)
        found = descriptions(result)
        assert len(found) == 1, f"同送信先で重複しています: {found}"
        assert "**移動元** <#200000000000000026>" in found[0] and "**移動先** <#200000000000000028>" in found[0], found

        # 💡 削除・編集ログの抜粋で秘匿らしい文字列を伏せる
        fake.run_command(
            "logs set",
            {"event": "message_delete", "channel": join_log},
            member=operator, guild=guild)
        fake.run_command(
            "logs set",
            {"event": "message_edit", "channel": join_log},
            member=operator, guild=guild)
        author = FakeMember(id="100000000000000004", name="poster")
        chunk = "abcdef" + "ABCDEF" + "0123456789"
        secrets = [
            "https://discord.com/api/" + "webhooks/"
            + "123456789012345678/" + chunk + "_-" + chunk,
            "MTIzNDU2Nzg5MDEyMzQ1Njc4OTA" + ".Gabcde."
            + chunk + "_-" + chunk + "01",
            "sk-" + chunk + "abcdef",
            "ghp_" + chunk + "abcdefABCD",
            "token=" + chunk,
            "AbCdEf0123456789" + "GhIjKlMnOpQrStUvWxYz0123",
        ]
        normal = "今日は通常の文章です。https://example.com/page を見てね"
        body = normal + "\n" + "\n".join(secrets)
        result = fake.dispatch_message_delete(
            body, author=author, channel=chat, guild=guild)
        found = descriptions(result)
        assert len(found) == 1, found
        text = found[0]
        for secret in secrets:
            assert secret not in text, f"秘匿が残っています: {secret}"
        assert chunk not in text, text
        assert "今日は通常の文章です" in text, text
        assert "https://example.com/page" in text, text
        assert "秘匿のため省略" in text, text
        assert "Webhook URLのため省略" in text, text

        # 💡 編集ログの変更前・変更後どちらも伏せる
        before_msg = FakeMessage(
            content="前 Bearer " + chunk,
            author=author, channel=chat, guild=guild)
        after_msg = FakeMessage(
            content="後 api_key: " + chunk + " 通常文",
            author=author, channel=chat, guild=guild)
        result = fake.dispatch_event(
            "message_edit",
            {"message": after_msg, "before": before_msg,
             "after": after_msg, "author": author, "member": author,
             "channel": chat, "guild": guild},
            member=author, guild=guild)
        found = descriptions(result)
        assert len(found) == 1, found
        assert chunk not in found[0], found
        assert "通常文" in found[0], found

        # 💡 長文（4000文字）の削除でもマスキングが落ちずログが出る
        long_body = "あ" * 2000 + " token=" + chunk + " " + "い" * 2000
        result = fake.dispatch_message_delete(
            long_body, author=author, channel=chat, guild=guild)
        found = descriptions(result)
        assert len(found) == 1, found
        assert chunk not in found[0], found

        # 💡 括弧にくっついた秘匿も伏せる
        result = fake.dispatch_message_delete(
            "確認 [ghp_" + chunk + "abcdefABCD] と (token=" + chunk + ")",
            author=author, channel=chat, guild=guild)
        found = descriptions(result)
        assert len(found) == 1, found
        assert chunk not in found[0], found

        # 💡 記号だけの長い語でも落ちない
        result = fake.dispatch_message_delete(
            "。" * 500 + " 通常文 " + "、" * 500,
            author=author, channel=chat, guild=guild)
        found = descriptions(result)
        assert len(found) == 1, found

        # 💡 語数が多い長文でも落ちず、末尾の秘匿を伏せる
        many_words = " ".join(["通常の単語です"] * 120)
        result = fake.dispatch_message_delete(
            many_words + " token=" + chunk,
            author=author, channel=chat, guild=guild)
        found = descriptions(result)
        assert len(found) == 1, found
        assert chunk not in found[0], found

        # 💡 短い語が大量にある長文でも落ちない
        result = fake.dispatch_message_delete(
            " ".join(["a"] * 400) + " token=" + chunk,
            author=author, channel=chat, guild=guild)
        found = descriptions(result)
        assert len(found) == 1, found
        assert chunk not in found[0], found

        print("vc move and mask ok")
    finally:
        fake.close()


if __name__ == "__main__":
    main()
