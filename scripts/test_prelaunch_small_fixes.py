# 📌 公開前小修正（P2〜P12）の回帰検査
"""ログ送信失敗で後続が止まらないこと、ブラックリスト対象の
運営ランク0、@everyone指定の拒否、削除ログ用キャッシュの
自己投稿除外、スティッキー間引き、読み上げ・接続・文字起こし
失敗時の案内と録音削除、一時VCのカテゴリー不明時の中止を
偽Discordで確かめる。

使い方:
    python scripts/test_prelaunch_small_fixes.py
"""

from __future__ import annotations

import pathlib

from sabalang.errors import SabaError
from sabalang.fake import (
    FakeAttachment,
    FakeChannel,
    FakeDiscord,
    FakeGuild,
    FakeMember,
    FakeRole,
)
from sabalang.loader import load_program

ROOT = pathlib.Path(__file__).resolve().parent.parent


def texts(result) -> list[str]:
    """💡 アクション本文・埋め込み・返信を集める。"""
    found = [action.text or "" for action in result.actions]
    for action in result.actions:
        for embed in action.embeds:
            found.append(embed.get("title", ""))
            found.append(embed.get("description", ""))
    return found + list(result.replies)


def check_kagenui_log_failure() -> None:
    """💡 P2: ログ送信失敗でも自動ロール・歓迎が止まらず警告は間引く。"""
    fake = FakeDiscord(load_program(ROOT / "kagenui.saba"))
    try:
        log_channel = FakeChannel(
            id="200000000000000041", name="log")
        welcome = FakeChannel(
            id="200000000000000042", name="welcome")
        role = FakeRole(id="600000000000000041", name="member-role")
        guild = FakeGuild(
            channels=[log_channel, welcome], roles=[role], members=[])
        fake.store._data[("guild", guild.id, "log_channels")] = {
            "member_join": log_channel.id}
        fake.store._data[
            ("guild", guild.id, "autorole_user_role_id")] = role.id
        fake.store._data[
            ("guild", guild.id, "welcome_channel_id")] = welcome.id
        fake.store._data[
            ("guild", guild.id, "welcome_message")] = "ようこそ {user}"

        original_send = fake.adapter.send

        def failing_send(channel, payload):
            if getattr(channel, "id", "") == log_channel.id:
                raise SabaError("送信権限がありません（テスト）")
            return original_send(channel, payload)

        fake.adapter.send = failing_send
        warnings = 0
        for index in (1, 2):
            member = FakeMember(
                id=f"10000000000000004{index}", name=f"new{index}")
            result = fake.dispatch_member_join(member, guild=guild)
            kinds = [action.kind for action in result.actions]
            assert "add_role" in kinds, kinds
            assert any(
                action.kind == "send"
                and action.channel is not None
                and action.channel.id == welcome.id
                and "ようこそ" in (action.text or "")
                for action in result.actions), texts(result)
            warnings += sum(
                1 for text in texts(result)
                if text.startswith("ログを送信できませんでした"))
        # 💡 2回失敗しても警告は1回だけ（10分間引き）
        assert warnings == 1, warnings
    finally:
        fake.close()


def check_kagenui_cache_and_sticky() -> None:
    """💡 P5: 自己投稿はキャッシュせず、スティッキーは間引く。"""
    fake = FakeDiscord(load_program(ROOT / "kagenui.saba"))
    try:
        chat = FakeChannel(id="200000000000000043", name="chat")
        guild = FakeGuild(channels=[chat], members=[])
        attachment = FakeAttachment(
            id="700000000000000041", filename="pic.png", size=1024)
        self_bot = FakeMember(
            id=fake.bot_info.id, name="kagenui", bot=True)
        other_bot = FakeMember(
            id="100000000000000043", name="other-bot", bot=True)
        human = FakeMember(id="100000000000000044", name="human")

        def cache_size() -> int:
            cache = fake.store._data.get(
                ("guild", guild.id, "delete_log_cache"), {})
            return len(cache)

        # 💡 偽DiscordのメッセージIDは固定のため、保存の有無は
        # 💡 download_attachmentアクションとキャッシュ件数で見る
        def downloads(result) -> int:
            return sum(
                1 for action in result.actions
                if action.kind == "download_attachment")

        result = fake.dispatch_message(
            "自分の投稿", author=self_bot, channel=chat, guild=guild,
            attachments=[attachment])
        assert downloads(result) == 0, "Bot自身の投稿を保存しています"
        assert cache_size() == 0, "Bot自身の投稿をキャッシュしています"
        result = fake.dispatch_message(
            "他Botの投稿", author=other_bot, channel=chat, guild=guild,
            attachments=[attachment])
        assert downloads(result) == 1, texts(result)
        assert cache_size() == 1, cache_size()
        result = fake.dispatch_message(
            "人の投稿", author=human, channel=chat, guild=guild,
            attachments=[attachment])
        assert downloads(result) == 1, texts(result)

        # 💡 スティッキーは5件かつ30秒を満たすまで再投稿しない
        operator = FakeMember(
            id="100000000000000045", name="operator",
            permissions={"manage_guild"})
        result = fake.run_command(
            "sticky set",
            {"channel": chat, "message": "固定のお知らせです"},
            member=operator, guild=guild)
        assert any("設定しました" in text for text in texts(result))

        def sticky_sends(result) -> int:
            return sum(
                1 for action in result.actions
                if action.kind == "send"
                and "固定のお知らせです" in (action.text or ""))

        for index in range(5):
            result = fake.dispatch_message(
                f"投稿{index}", author=human, channel=chat, guild=guild)
            assert sticky_sends(result) == 0, (
                "間引き前に再投稿しています", texts(result))
        fake.advance_time(31)
        result = fake.dispatch_message(
            "間引き後の投稿", author=human, channel=chat, guild=guild)
        assert sticky_sends(result) == 1, texts(result)
        # 💡 every_post指定では投稿のたびに最下部へ再投稿する
        result = fake.run_command(
            "sticky set",
            {"channel": chat, "message": "固定のお知らせです",
             "every_post": True},
            member=operator, guild=guild)
        assert any("設定しました" in text for text in texts(result))
        for index in range(2):
            result = fake.dispatch_message(
                f"名乗り{index}", author=human, channel=chat, guild=guild)
            assert sticky_sends(result) == 1, (
                "every_postで再投稿していません", texts(result))
    finally:
        fake.close()


def check_kagenui_temp_vc() -> None:
    """💡 P8: 生成先カテゴリーが不明なら一時VCを作らない。"""
    fake = FakeDiscord(load_program(ROOT / "kagenui.saba"))
    try:
        genre = FakeChannel(
            id="200000000000000044", name="genre", type="category")
        lobby = FakeChannel(
            id="200000000000000045", name="lobby", type="voice")
        guild = FakeGuild(channels=[genre, lobby], members=[])
        member = FakeMember(id="100000000000000046", name="joiner")

        def set_lobby(category_id: str) -> None:
            fake.store._data[("guild", guild.id, "vc_lobbies")] = {
                lobby.id: {
                    "category_id": category_id,
                    "mode": "username", "base": ""}}

        # 💡 カテゴリー未登録かつロビーに親が無ければ作らない
        set_lobby("")
        before = len(guild.channels)
        result = fake.dispatch_voice_state(
            member, before_channel=None, after_channel=lobby,
            guild=guild)
        assert len(guild.channels) == before, (
            [channel.name for channel in guild.channels])
        assert any("一時VCを作成しませんでした" in text
                   for text in texts(result)), texts(result)

        # 💡 登録カテゴリーが削除済み（見つからない）でも作らない
        lobby.category = genre
        set_lobby("200000000000000099")
        result = fake.dispatch_voice_state(
            member, before_channel=None, after_channel=lobby,
            guild=guild)
        assert len(guild.channels) == before, (
            [channel.name for channel in guild.channels])

        # 💡 カテゴリーが分かれば従来どおり作って移動する
        set_lobby(genre.id)
        result = fake.dispatch_voice_state(
            member, before_channel=None, after_channel=lobby,
            guild=guild)
        assert len(guild.channels) == before + 1, (
            [channel.name for channel in guild.channels])
    finally:
        fake.close()


def check_seito_everyone() -> None:
    """💡 P4・P12: @everyoneを担当・役職ロールに指定できない。"""
    fake = FakeDiscord(load_program(ROOT / "seito.saba"))
    try:
        guild = FakeGuild(members=[])
        everyone = FakeRole(id=guild.id, name="@everyone")
        staff = FakeRole(id="600000000000000051", name="担当")
        yaei = FakeRole(id="600000000000000052", name="夜衛")
        category = FakeChannel(
            id="200000000000000051", name="相談", type="category")
        panel_channel = FakeChannel(
            id="200000000000000052", name="受付")
        guild.channels = [category, panel_channel]
        guild.roles = [everyone, staff, yaei]
        admin = FakeMember(
            id="100000000000000051", name="admin",
            permissions={"manage_guild"})
        guild.members = [admin]

        result = fake.run_command(
            "ticket panel",
            {"channel": panel_channel, "category": category,
             "staff_role": everyone},
            member=admin, guild=guild)
        assert any("everyoneはチケット担当ロールに指定できません"
                   in text for text in texts(result)), texts(result)
        assert not fake.store._data.get(
            ("guild", guild.id, "ticket_staff_role"))

        result = fake.run_command(
            "tsukigakure panel",
            {"channel": panel_channel, "category": category,
             "staff_role": everyone},
            member=admin, guild=guild)
        assert any("everyoneは月隠れ担当ロールに指定できません"
                   in text for text in texts(result)), texts(result)
        assert not fake.store._data.get(
            ("guild", guild.id, "tsuki_staff_role"))

        # 💡 1つでも@everyoneがあれば部分更新もしない
        result = fake.run_command(
            "staff-roles set",
            {"yaei": everyone, "yaji": staff},
            member=admin, guild=guild)
        assert any("everyoneは役職ロールに指定できません"
                   in text for text in texts(result)), texts(result)
        assert not fake.shared_store._data.get(
            ("guild", guild.id, "staff_roles"))

        # 💡 通常ロールなら従来どおり登録・設置できる
        result = fake.run_command(
            "staff-roles set", {"yaei": yaei},
            member=admin, guild=guild)
        assert any("役職ロールを登録しました" in text
                   for text in texts(result)), texts(result)
        result = fake.run_command(
            "ticket panel",
            {"channel": panel_channel, "category": category,
             "staff_role": staff},
            member=admin, guild=guild)
        assert any("チケット受付パネルを設置しました" in text
                   for text in texts(result)), texts(result)

        # 💡 既存データに@everyone登録が残っていても運営判定に使わない
        fake.shared_store._data[("guild", guild.id, "staff_roles")] = {
            "yaei": guild.id}
        plain = FakeMember(
            id="100000000000000052", name="plain", roles=[everyone])
        result = fake.run_command(
            "staff-roles show", {}, member=plain, guild=guild)
        assert any("夜衛以上" in text for text in texts(result)), (
            texts(result))
    finally:
        fake.close()


def check_voice_blacklist_rank(filename: str) -> None:
    """💡 P3: ブラックリスト対象者は役職・管理権限でもランク0。"""
    fake = FakeDiscord(load_program(ROOT / filename))
    try:
        kinji = FakeRole(id="600000000000000061", name="近侍")
        guild = FakeGuild(channels=[], roles=[kinji], members=[])
        fake.shared_store._data[("guild", guild.id, "staff_roles")] = {
            "kinji": kinji.id}
        blocked = FakeMember(
            id="100000000000000061", name="blocked", roles=[kinji],
            permissions={"manage_guild"})
        fake.shared_store._data[
            ("member", f"{guild.id}:{blocked.id}", "blacklisted")
        ] = True
        result = fake.run_command(
            "guild-config set", {"enabled": True},
            member=blocked, guild=guild)
        assert any("変更できませんでした" in text
                   for text in texts(result)), (filename, texts(result))
        assert not fake.store._data.get(
            ("guild", guild.id, "ra_enabled"))

        # 💡 ブラックリストでなければ近侍として変更できる
        allowed = FakeMember(
            id="100000000000000062", name="allowed", roles=[kinji])
        result = fake.run_command(
            "guild-config set", {"enabled": True},
            member=allowed, guild=guild)
        assert any("更新しました" in text
                   for text in texts(result)), (filename, texts(result))
    finally:
        fake.close()


def check_voice_failures() -> None:
    """💡 P6: speak・join_voice失敗の案内と録音削除の到達。"""
    fake = FakeDiscord(load_program(ROOT / "kotonoha.saba"))
    try:
        vc = FakeChannel(
            id="200000000000000061", name="vc", type="voice")
        chat = FakeChannel(id="200000000000000062", name="chat")
        member = FakeMember(
            id="100000000000000063", name="user", voice_channel=vc)
        vc.members = [member]
        guild = FakeGuild(channels=[vc, chat], members=[member])
        fake.store._data[("guild", guild.id, "ra_enabled")] = 1

        result = fake.run_command(
            "join", {}, member=member, guild=guild, channel=chat)
        assert any("接続を開始しました" in text
                   for text in texts(result)), texts(result)

        # 💡 join_voice失敗は例外にせず案内する
        original_join = fake.adapter.join_voice

        def failing_join(channel, guild_arg, options):
            raise SabaError("接続権限がありません（テスト）")

        fake.adapter.join_voice = failing_join
        result = fake.run_command(
            "join", {"channel": vc},
            member=member, guild=guild, channel=chat)
        assert any("ボイスチャンネルに接続できませんでした" in text
                   for text in texts(result)), texts(result)
        fake.adapter.join_voice = original_join

        # 💡 /sayのspeak失敗は例外にせず案内する
        original_speak = fake.adapter.speak

        def failing_speak(guild_arg, text, options):
            raise SabaError("エンジン停止中（テスト）")

        fake.adapter.speak = failing_speak
        result = fake.run_command(
            "say", {"text": "こんにちは"},
            member=member, guild=guild, channel=chat)
        assert any("読み上げできませんでした" in text
                   for text in texts(result)), texts(result)

        # 💡 自動読み上げ失敗の案内は10分に1回へ間引く
        notices = 0
        for index in range(2):
            result = fake.dispatch_message(
                f"発言{index}", author=member, channel=chat,
                guild=guild)
            notices += sum(
                1 for text in texts(result)
                if "読み上げに失敗しました" in text
                and "案内は10分に1回" in text)
        assert notices == 1, notices
        fake.adapter.speak = original_speak

        # 💡 文字起こしも失敗案内の送信も失敗しても録音は削除する
        result = fake.run_command(
            "transcribe start", {},
            member=member, guild=guild, channel=chat)
        assert any("文字起こしを開始しました" in text
                   for text in texts(result)), texts(result)
        result = fake.run_command(
            "transcribe stop", {},
            member=member, guild=guild, channel=chat)
        assert any("文字起こしを停止しました" in text
                   for text in texts(result)), texts(result)

        def failing_transcribe(source, options):
            raise SabaError("STT停止中（テスト）")

        def failing_send(channel, payload):
            raise SabaError("送信権限がありません（テスト）")

        fake.adapter.transcribe_file = failing_transcribe
        fake.adapter.send = failing_send
        result = fake.finish_recording(guild)
        kinds = [action.kind for action in result.actions]
        assert "delete_recording" in kinds, (kinds, texts(result))
        assert any("録音ファイルを削除しました" in text
                   for text in texts(result)), texts(result)
    finally:
        fake.close()


def main() -> None:
    """💡 公開前小修正の回帰検査を実行する。"""
    check_kagenui_log_failure()
    check_kagenui_cache_and_sticky()
    check_kagenui_temp_vc()
    check_seito_everyone()
    check_voice_blacklist_rank("kotonoha.saba")
    check_voice_blacklist_rank("tsumugikoto.saba")
    check_voice_failures()
    print("prelaunch small fixes ok")


if __name__ == "__main__":
    main()
