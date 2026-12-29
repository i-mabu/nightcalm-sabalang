# 📌 ログ安全ガードとチケット作成時非公開化の回帰検査
"""2026-12-28に本番反映で欠落したガードの復元を偽Discordで確かめる。

- 希望外カテゴリーのスレッド・未登録カテゴリーのVC入退室が
  @everyone閲覧可の全体録へ流れない
- 参加ログが招待経由ログと重複しない（1件だけ）
- チケット・月隠れ等の部屋の編集・削除が編集録・削除録へ残らない
- ログ送信に失敗しても後続処理（一時VC作成）が止まらない
- 影縫自身の固定コピー削除（deleting_ids集合・同文）が削除ログに出ない
- 送信先未定のログだけ式神設定チャンネルへ送られ、ガード対象は送られない
- チケット・月隠れは@everyone閲覧拒否カテゴリーの下でだけ作られ、
  作成直後に本人・運営許可と@everyone拒否がそろう

使い方:
    python scripts/test_log_safety_guards.py
"""

from __future__ import annotations

import pathlib

from sabalang.errors import SabaError
from sabalang.fake import (
    FakeChannel,
    FakeDiscord,
    FakeGuild,
    FakeMember,
    FakeMessage,
    FakeRole,
    FakeThread,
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


def check_kagenui() -> None:
    """💡 影縫のログガード一式を検査する。"""
    fake = FakeDiscord(load_program(ROOT / "kagenui.saba"))
    try:
        overall = FakeChannel(id="200000000000000101", name="overall-log")
        category_log = FakeChannel(
            id="200000000000000102", name="category-log")
        chat = FakeChannel(id="200000000000000103", name="chat")
        wanted = FakeChannel(
            id="200000000000000104", name="wanted", type="category")
        unwanted = FakeChannel(
            id="200000000000000105", name="unwanted", type="category")
        wanted_parent = FakeChannel(
            id="200000000000000106", name="wanted-parent",
            category=wanted)
        unwanted_parent = FakeChannel(
            id="200000000000000107", name="unwanted-parent",
            category=unwanted)
        vc_unwanted = FakeChannel(
            id="200000000000000108", name="vc-unwanted", type="voice",
            category=unwanted)
        vc_plain = FakeChannel(
            id="200000000000000109", name="vc-plain", type="voice")
        ticket_room = FakeChannel(
            id="200000000000000110", name="ticket-1", category=unwanted)
        guild = FakeGuild(channels=[
            overall, category_log, chat, wanted, unwanted,
            wanted_parent, unwanted_parent, vc_unwanted, vc_plain,
            ticket_room])
        operator = FakeMember(
            id="100000000000000101", name="operator",
            permissions={"manage_guild"})
        member = FakeMember(id="100000000000000102", name="member-a")
        for event in ("thread", "voice_join", "voice_leave",
                      "member_join", "invite_join", "message_edit",
                      "message_delete"):
            fake.run_command(
                "logs set", {"event": event, "channel": overall},
                member=operator, guild=guild)
        fake.run_command(
            "logs set",
            {"event": "thread_category", "channel": category_log,
             "target_id": wanted.id},
            member=operator, guild=guild)

        # 🔐 希望外カテゴリーのスレッドは全体録へ流れない
        result = fake.dispatch_thread_create(
            FakeThread(name="secret-thread", guild=guild,
                       parent=unwanted_parent, category=unwanted), guild=guild)
        assert descriptions(result) == [], descriptions(result)
        # 💡 希望カテゴリーはカテゴリー別録へ、カテゴリー無しは全体へ
        result = fake.dispatch_thread_create(
            FakeThread(name="wanted-thread", guild=guild,
                       parent=wanted_parent, category=wanted), guild=guild)
        assert len(descriptions(result)) == 1, descriptions(result)
        plain_thread = FakeThread(
            name="plain-thread", guild=guild, parent=chat)
        plain_thread.category = None
        result = fake.dispatch_thread_create(plain_thread, guild=guild)
        assert len(descriptions(result)) == 1, descriptions(result)

        # 🔐 未登録カテゴリーのVC入退室は全体録へ流れない
        result = fake.dispatch_voice_state(
            member, before_channel=None, after_channel=vc_unwanted,
            guild=guild)
        assert descriptions(result) == [], descriptions(result)
        result = fake.dispatch_voice_state(
            member, before_channel=None, after_channel=vc_plain,
            guild=guild)
        assert len(descriptions(result)) == 1, descriptions(result)

        # 💡 参加ログは1件だけ（招待経由と重ねない）
        result = fake.dispatch_member_join(member, guild=guild)
        found = descriptions(result)
        assert len(found) == 1, found

        # 🔐 チケット部屋の編集・削除・一括削除はログへ残らない
        author = FakeMember(id="100000000000000103", name="poster")
        before_msg = FakeMessage(
            content="相談の本文です", author=author,
            channel=ticket_room, guild=guild)
        after_msg = FakeMessage(
            content="相談の本文です（修正）", author=author,
            channel=ticket_room, guild=guild)
        result = fake.dispatch_event(
            "message_edit",
            {"message": after_msg, "before": before_msg,
             "after": after_msg, "author": author, "member": author,
             "channel": ticket_room, "guild": guild},
            member=author, guild=guild)
        assert descriptions(result) == [], descriptions(result)
        result = fake.dispatch_message_delete(
            "相談の本文です", author=author, channel=ticket_room,
            guild=guild)
        assert descriptions(result) == [], descriptions(result)
        result = fake.dispatch_message_bulk_delete(
            2, channel=ticket_room, guild=guild)
        assert descriptions(result) == [], descriptions(result)
        # 💡 通常チャンネルの削除は従来どおり記録される
        result = fake.dispatch_message_delete(
            "通常の本文です", author=author, channel=chat, guild=guild)
        assert len(descriptions(result)) == 1, descriptions(result)

        # 🔐 登録済み除外カテゴリー配下も編集・削除ログへ残らない
        fake.store._data[("guild", guild.id, "log_excluded_targets")] = {
            unwanted.id: True}
        result = fake.dispatch_message_delete(
            "除外カテゴリーの本文です", author=author,
            channel=unwanted_parent, guild=guild)
        assert descriptions(result) == [], descriptions(result)
        fake.store._data[("guild", guild.id, "log_excluded_targets")] = {}

        # 💡 影縫自身の固定コピー削除は削除ログに出ない
        fake.store._data[("guild", guild.id, "sticky_messages")] = {
            chat.id: {"message": "固定文です", "message_id": "999",
                      "deleting_ids": ["200000000000000201"]}}
        own = FakeMember(
            id=fake.bot_info.id, name="kagenui", bot=True)
        result = fake.dispatch_message_delete(
            "固定文です", author=own, channel=chat, guild=guild)
        assert descriptions(result) == [], descriptions(result)

        # 💡 ログ送信に失敗しても後続の一時VC作成が止まらない
        lobby = FakeChannel(
            id="200000000000000111", name="lobby", type="voice",
            category=wanted)
        guild.channels.append(lobby)
        fake.run_command(
            "logs set",
            {"event": "voice_category_join", "channel": category_log,
             "target_id": wanted.id},
            member=operator, guild=guild)
        fake.store._data[("guild", guild.id, "vc_lobbies")] = {
            lobby.id: {"category_id": wanted.id, "mode": "username"}}
        original_send = fake.adapter.send

        def failing_send(channel, payload):
            if getattr(channel, "id", "") == category_log.id:
                raise SabaError("送信権限がありません（テスト）")
            return original_send(channel, payload)

        fake.adapter.send = failing_send
        try:
            result = fake.dispatch_voice_state(
                member, before_channel=None, after_channel=lobby,
                guild=guild)
        finally:
            fake.adapter.send = original_send
        assert any(action.kind == "create_channel"
                   for action in result.actions), result.actions
        # 💡 送信先未定の種別だけ式神設定チャンネルへ送られる
        ops = FakeChannel(id="200000000000000112", name="ops")
        guild.channels.append(ops)
        fake.shared_store._data[("guild", guild.id, "ops_channel_id")] = ops.id
        fake.run_command(
            "logs disable", {"event": "message_edit"},
            member=operator, guild=guild)
        before_msg = FakeMessage(
            content="編集前です", author=author, channel=chat, guild=guild)
        after_msg = FakeMessage(
            content="編集後です", author=author, channel=chat, guild=guild)
        result = fake.dispatch_event(
            "message_edit",
            {"message": after_msg, "before": before_msg,
             "after": after_msg, "author": author, "member": author,
             "channel": chat, "guild": guild},
            member=author, guild=guild)
        sent = [a for a in result.actions if a.embeds]
        assert len(sent) == 1 and sent[0].channel.id == ops.id, sent
        # 🔐 ガード対象（希望外スレッド・未登録VC）は式神設定へも送らない
        result = fake.dispatch_thread_create(
            FakeThread(name="secret-thread-2", guild=guild,
                       parent=unwanted_parent, category=unwanted),
            guild=guild)
        assert descriptions(result) == [], descriptions(result)
        result = fake.dispatch_voice_state(
            member, before_channel=None, after_channel=vc_unwanted,
            guild=guild)
        assert descriptions(result) == [], descriptions(result)
        print("kagenui log safety guards ok")
    finally:
        fake.close()


def check_seito() -> None:
    """💡 星燈のチケット作成時非公開化を検査する。"""
    source = read_bot_source("seito.saba")
    # 🔐 相談部屋の作成はすべて非公開カテゴリー確認つき経路を通る
    assert source.count("make_private_channel(") >= 6, (
        "make_private_channelの利用箇所が不足しています")
    assert 'make_channel("ticket-' not in source
    assert 'make_channel("tsukigakure-' not in source
    assert 'make_channel("月隠れVC-' not in source
    assert "category_is_private" in source

    fake = FakeDiscord(load_program(ROOT / "seito.saba"))
    try:
        panel_channel = FakeChannel(
            id="200000000000000301", name="panel")
        private_category = FakeChannel(
            id="200000000000000302", name="support", type="category")
        public_category = FakeChannel(
            id="200000000000000303", name="public", type="category")
        guild = FakeGuild(channels=[
            panel_channel, private_category, public_category])
        # 🔐 作成先カテゴリー自体が@everyone閲覧拒否の状態にする
        private_category.overwrites = [{
            "target_id": guild.id, "target_type": "role",
            "target_name": "@everyone", "allow": [],
            "deny": ["view_channel", "send_messages"]}]
        staff_role = FakeRole(
            id="100000000000000301", name="staff")
        guild.roles.append(FakeRole(id=guild.id, name="@everyone"))
        guild.roles.append(staff_role)
        operator = FakeMember(
            id="100000000000000302", name="operator",
            permissions={"administrator", "manage_guild"})
        member = FakeMember(id="100000000000000303", name="asker")
        guild.members.extend([operator, member])

        # 🔐 公開カテゴリーではパネル設置自体を拒否する
        result = fake.run_command(
            "ticket panel",
            {"channel": panel_channel, "category": public_category,
             "staff_role": staff_role},
            member=operator, guild=guild)
        assert any("設置されませんでした" in reply
                   for reply in result.replies), result.replies
        # 💡 非公開カテゴリーでは設置できる
        result = fake.run_command(
            "ticket panel",
            {"channel": panel_channel, "category": private_category,
             "staff_role": staff_role},
            member=operator, guild=guild)
        assert any("設置しました" in reply
                   for reply in result.replies), result.replies

        # 💡 チケット作成直後に@everyone拒否・本人許可がそろう
        result = fake.dispatch_button(
            "ticket_open_confirm", member=member,
            channel=panel_channel, guild=guild)
        created = [
            channel for channel in guild.channels
            if channel.name.startswith("ticket-")]
        assert len(created) == 1, [c.name for c in guild.channels]
        overwrites = {
            entry["target_id"]: entry
            for entry in created[0].overwrites}
        everyone = overwrites.get(guild.id, {})
        assert "view_channel" in everyone.get("deny", []), overwrites
        owner = overwrites.get(member.id, {})
        assert "view_channel" in owner.get("allow", []), overwrites
        assert "send_messages" in owner.get("allow", []), overwrites
        assert any("チケット" in reply and "開きました" in reply
                   for reply in result.replies), result.replies
        print("seito private ticket creation ok")
    finally:
        fake.close()


def check_read_aloud() -> None:
    """💡 言ノ葉・紡言の失敗捕捉がそろっているか検査する。"""
    for name in ("kotonoha", "tsumugikoto"):
        source = read_bot_source(f"{name}.saba")
        for phrase in (
                "自動読み上げに失敗しました",
                "speak_warned_at",
                "録音中の告知を送信できませんでした",
                "文字起こし失敗の案内を送信できませんでした",
                "読み上げを受け付けできませんでした"):
            assert phrase in source, (name, phrase)
    print("read-aloud failure capture ok")


def main() -> None:
    """💡 全検査を実行する。"""
    check_kagenui()
    check_seito()
    check_read_aloud()
    print("log safety guards ok")


if __name__ == "__main__":
    main()
