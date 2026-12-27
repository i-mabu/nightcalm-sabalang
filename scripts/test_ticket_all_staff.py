# 📌 チケット・月隠れ担当を運営全員にする回帰検査
"""登録済み6役職すべてがチケット／月隠れ部屋と専用VCを
閲覧・対応でき、作成時通知がサイレントメンション
（役職メンション表示・通知なし）になることを
偽Discordで確かめる。一般ロールには許可を出さない。

使い方:
    python scripts/test_ticket_all_staff.py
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
KEYS = ["tsukishu", "kinji", "tsukiji", "yoimori", "yaji", "yaei"]


def overwrites(channel) -> dict:
    """💡 チャンネルの権限上書きを対象IDで引ける形にする。"""
    return {entry["target_id"]: entry for entry in channel.overwrites}


def check_room(channel, roles, everyone, general, author) -> None:
    """💡 部屋の閲覧許可が運営全員だけに付いているか確かめる。"""
    entries = overwrites(channel)
    assert "view_channel" in entries[everyone.id]["deny"], entries
    assert "view_channel" in entries[author.id]["allow"], entries
    for role in roles:
        assert {"view_channel", "send_messages"} <= set(
            entries[role.id]["allow"]), (role.name, entries)
    assert general.id not in entries, entries


def check_silent_notice(result, roles) -> None:
    """💡 作成時通知がサイレントメンションで全役職を表示するか確かめる。"""
    notices = [action for action in result.actions
               if "担当:" in (action.text or "")]
    assert len(notices) == 1, [action.text for action in result.actions]
    notice = notices[0]
    for role in roles:
        assert f"<@&{role.id}>" in notice.text, notice.text
    assert "@silent" not in notice.text, notice.text
    assert notice.payload.get("silent") is True, notice.payload
    assert notice.silent is True, notice
    allowed = notice.payload.get("allowed_mentions", {})
    assert allowed.get("roles") is True, allowed
    assert allowed.get("everyone") is False, allowed


def main() -> None:
    """💡 チケット・月隠れ・専用VCの担当範囲を検査する。"""
    fake = FakeDiscord(load_program(ROOT / "seito.saba"))
    try:
        roles = [FakeRole(id=f"60000000000000010{index}", name=key)
                 for index, key in enumerate(KEYS)]
        everyone = FakeRole(id="300000000000000001", name="@everyone")
        general = FakeRole(id="600000000000000199", name="general")
        category = FakeChannel(
            id="200000000000000010", name="相談", type="category")
        author = FakeMember(id="100000000000000020", name="asker")
        member = FakeMember(id="100000000000000021", name="member")
        block = FakeMember(id="100000000000000022", name="block")
        admin = FakeMember(
            id="100000000000000023", name="admin",
            permissions={"manage_guild"})
        guild = FakeGuild(
            channels=[category],
            roles=[everyone, general, *roles],
            members=[author, member, block, admin])
        fake.shared_store._data[("guild", guild.id, "staff_roles")] = {
            key: role.id for key, role in zip(KEYS, roles)}
        # 💡 パネル担当は月司のまま（重複しても1回だけ許可する）
        for key in ("ticket_category", "tsuki_category"):
            fake.store._data[("guild", guild.id, key)] = category.id
        for key in ("ticket_staff_role", "tsuki_staff_role"):
            fake.store._data[("guild", guild.id, key)] = roles[2].id

        result = fake.dispatch_button(
            "ticket_open", member=author, guild=guild)
        tickets = [channel for channel in guild.channels
                   if channel.name.startswith("ticket-")]
        assert len(tickets) == 1, [c.name for c in guild.channels]
        check_room(tickets[0], roles, everyone, general, author)
        check_silent_notice(result, roles)

        result = fake.dispatch_button(
            "tsuki_open", member=author, guild=guild)
        rooms = [channel for channel in guild.channels
                 if channel.name.startswith("tsukigakure-")]
        assert len(rooms) == 1, [c.name for c in guild.channels]
        check_room(rooms[0], roles, everyone, general, author)
        check_silent_notice(result, roles)

        fake.run_command(
            "tsukigakure vc", {"member": member, "block": block},
            member=admin, guild=guild)
        voice = [channel for channel in guild.channels
                 if channel.type == "voice"]
        assert len(voice) == 1, [c.name for c in guild.channels]
        entries = overwrites(voice[0])
        for role in roles:
            assert {"view_channel", "connect", "speak"} <= set(
                entries[role.id]["allow"]), (role.name, entries)
        assert general.id not in entries, entries
        assert "view_channel" in entries[block.id]["deny"], entries
        print("ticket all staff ok")
    finally:
        fake.close()


if __name__ == "__main__":
    main()
