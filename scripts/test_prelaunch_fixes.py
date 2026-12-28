# 📌 公開前テスト指摘の回帰検査
"""固定解除ランク・ブラックリスト保護と一覧・月隠れの
重複防止／担当通知／専用VC非公開を偽Discordで確かめる。

使い方:
    python scripts/test_prelaunch_fixes.py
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


def check_kagenui() -> None:
    """💡 影縫の権限まわりを検査する。"""
    fake = FakeDiscord(load_program(ROOT / "kagenui.saba"))
    try:
        yaji = FakeRole(id="600000000000000002", name="夜司")
        yoimori = FakeRole(id="600000000000000003", name="宵守")
        kinji = FakeRole(id="600000000000000004", name="近侍")
        tsukishu = FakeRole(id="600000000000000005", name="月主")
        owner = FakeMember(id="100000000000000010", name="owner")
        author2 = FakeMember(
            id="100000000000000011", name="yaji-user", roles=[yaji])
        author3 = FakeMember(
            id="100000000000000012", name="yoimori-user",
            roles=[yoimori])
        author4 = FakeMember(
            id="100000000000000013", name="kinji-user", roles=[kinji])
        target4 = FakeMember(
            id="100000000000000014", name="kinji-target", roles=[kinji])
        target_tsuki = FakeMember(
            id="100000000000000015", name="tsuki-target",
            roles=[tsukishu])
        target = FakeMember(id="100000000000000016", name="target")
        chat = FakeChannel(id="200000000000000001", name="chat")
        guild = FakeGuild(
            channels=[chat],
            roles=[yaji, yoimori, kinji, tsukishu],
            members=[owner, author2, author3, author4, target4,
                     target_tsuki, target],
            owner=owner)
        fake.shared_store._data[("guild", guild.id, "staff_roles")] = {
            "yaji": yaji.id, "yoimori": yoimori.id,
            "kinji": kinji.id, "tsukishu": tsukishu.id}

        # 💡 所有者・月主・ランク4同士は対象にできない
        for author, victim, expected in (
                (author4, owner, "サーバー所有者"),
                (author4, target_tsuki, "月主"),
                (author4, target4, "同格以上")):
            result = fake.run_command(
                "blacklist add",
                {"user": victim, "reason": "test"},
                member=author, guild=guild)
            assert any(expected in reply for reply in result.replies), (
                expected, result.replies)

        # 💡 通常メンバーは追加でき、一覧と1名表示の両方が出る
        result = fake.run_command(
            "blacklist add", {"user": target, "reason": "test"},
            member=author2, guild=guild)
        assert any("追加しました" in reply for reply in result.replies)
        result = fake.run_command(
            "blacklist show", {}, member=author2, guild=guild)
        titles = [embed.get("title", "")
                  for action in result.actions
                  for embed in action.embeds]
        assert any("ブラックリスト一覧（全1件）" in title
                   for title in titles), titles
        result = fake.run_command(
            "blacklist show", {"user": target},
            member=author2, guild=guild)
        descriptions = [embed.get("description", "")
                        for action in result.actions
                        for embed in action.embeds]
        assert any("ブラックリスト対象です" in text
                   for text in descriptions), descriptions

        # 💡 固定解除は夜司ではできず、宵守でできる
        fake.run_command(
            "sticky set", {"channel": chat, "message": "pin"},
            member=author2, guild=guild)
        result = fake.run_command(
            "sticky remove", {"channel": chat},
            member=author2, guild=guild)
        assert any("宵守・月司以上" in reply
                   for reply in result.replies), result.replies
        result = fake.run_command(
            "sticky remove", {"channel": chat},
            member=author3, guild=guild)
        assert any("解除しました" in reply
                   for reply in result.replies), result.replies
    finally:
        fake.close()


def check_seito() -> None:
    """💡 星燈の月隠れまわりを検査する。"""
    fake = FakeDiscord(load_program(ROOT / "seito.saba"))
    try:
        staff = FakeRole(id="600000000000000010", name="月隠れ担当")
        everyone = FakeRole(id="300000000000000001", name="@everyone")
        category = FakeChannel(
            id="200000000000000010", name="相談", type="category")
        author = FakeMember(id="100000000000000020", name="asker")
        member = FakeMember(id="100000000000000021", name="member")
        block = FakeMember(id="100000000000000022", name="block")
        admin = FakeMember(
            id="100000000000000023", name="admin",
            permissions={"manage_guild"})
        # 🔐 相談部屋の作成先カテゴリーは@everyone閲覧拒否が前提です
        category.overwrites = [{
            "target_id": everyone.id, "target_type": "role",
            "target_name": "@everyone", "allow": [],
            "deny": ["view_channel", "send_messages"]}]
        guild = FakeGuild(
            channels=[category], roles=[everyone, staff],
            members=[author, member, block, admin])
        fake.store._data[("guild", guild.id, "tsuki_category")] = (
            category.id)
        fake.store._data[("guild", guild.id, "tsuki_staff_role")] = (
            staff.id)

        # 💡 ボタンで確認画面を出し、「開く」で部屋を作って担当へ通知する
        result = fake.dispatch_button(
            "tsuki_open", member=author, guild=guild)
        titles = [embed.get("title", "")
                  for action in result.actions
                  for embed in action.embeds]
        assert any("月隠れ相談を開きますか" in title
                   for title in titles), titles
        result = fake.dispatch_button(
            "tsuki_open_confirm", member=author, guild=guild)
        texts = [action.text for action in result.actions]
        assert any(f"<@&{staff.id}>" in text for text in texts), texts
        rooms = [channel for channel in guild.channels
                 if channel.name.startswith("tsukigakure-")]
        assert len(rooms) == 1, [c.name for c in guild.channels]

        # 💡 重ねて押しても2件目は作らない
        result = fake.dispatch_button(
            "tsuki_open", member=author, guild=guild)
        assert any("すでに開いている月隠れ相談" in reply
                   for reply in result.replies), result.replies
        rooms = [channel for channel in guild.channels
                 if channel.name.startswith("tsukigakure-")]
        assert len(rooms) == 1, [c.name for c in guild.channels]

        # 💡 専用VCは閲覧も接続も全体へdenyする
        fake.run_command(
            "tsukigakure vc", {"member": member, "block": block},
            member=admin, guild=guild)
        voice = [channel for channel in guild.channels
                 if channel.type == "voice"]
        assert len(voice) == 1, [c.name for c in guild.channels]
        overwrites = {entry["target_id"]: entry
                      for entry in voice[0].overwrites}
        assert set(overwrites[everyone.id]["deny"]) == {
            "view_channel", "connect"}, overwrites
        assert set(overwrites[block.id]["deny"]) == {
            "view_channel", "connect"}, overwrites
        assert "view_channel" in overwrites[member.id]["allow"]
        assert "view_channel" in overwrites[staff.id]["allow"]
    finally:
        fake.close()


def main() -> None:
    """💡 公開前指摘の回帰検査を実行する。"""
    check_kagenui()
    check_seito()
    print("prelaunch fixes ok")


if __name__ == "__main__":
    main()
