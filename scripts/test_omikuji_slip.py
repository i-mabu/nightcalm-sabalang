# 📌 おみくじの紙面表示（番号・和歌・項目欄）の回帰検査
"""星燈 `/omikuji` の籤らしい表示を偽Discordで確かめる。

- 引くと籤番号（第○番）・和歌・項目8つ（願い事〜健康）・
  開運色・開運アイテムが埋め込み欄で返り、運勢ごとの色になる
- 同日の再実行では保存済みの籤がそのまま返る（番号も項目も不変）
- 旧形式（運勢文字列だけ保存済み）の当日分でも壊れず、籤へ
  移して保存され、凶・大凶では結び案内が付く
- 運勢の出方は大吉15・中吉20・小吉20・吉25・末吉12・凶6・
  大凶2%の重み付けになっている（多数回引いて大まかに確かめる）

使い方:
    python scripts/test_omikuji_slip.py
"""

from __future__ import annotations

import os
import pathlib
import re
from datetime import datetime, timedelta, timezone

# 💡 bearer_envは実環境変数を見るため、検査用のダミーを入れておく
os.environ.setdefault("YANAGI_INTEGRATION_SECRET", "test-secret")

from sabalang.fake import FakeChannel, FakeDiscord, FakeGuild, FakeMember
from sabalang.loader import load_program

ROOT = pathlib.Path(__file__).resolve().parent.parent
JST = timezone(timedelta(hours=9))
GUILD = "300000000000000001"
OMIKUJI_CHANNEL = "200000000000000101"
FIELD_NAMES = ["運勢", "願い事", "待ち人", "失せ物", "旅行", "学問",
               "商い", "縁談", "健康", "開運色", "開運アイテム"]
COLORS = {
    "🌅 初日の出": 0xE67E22, "大吉": 0xD4AF37, "中吉": 0xF4A261,
    "小吉": 0xE9C46A, "吉": 0x7FB069, "末吉": 0x577590,
    "凶": 0x4A4E69, "大凶": 0x22223B,
}


def build() -> tuple[FakeDiscord, FakeGuild, FakeChannel]:
    """💡 偽Discordとサーバーを用意する。"""
    channel = FakeChannel(id=OMIKUJI_CHANNEL, name="omikuji")
    guild = FakeGuild(id=GUILD, name="夜凪", channels=[channel])
    environ = {
        "NIGHTCALM_ALLOWED_GUILD_IDS": GUILD,
        "YANAGI_API_BASE_URL": "https://yanagisaba.pages.dev",
        "NIGHTCALM_OMIKUJI_CHANNEL_IDS": OMIKUJI_CHANNEL,
    }
    fake = FakeDiscord(load_program(ROOT / "seito.saba"),
                       environ=environ)
    return fake, guild, channel


def draw(fake, guild, channel, member_id: str) -> dict:
    """💡 おみくじを引いて埋め込みを返す。"""
    member = FakeMember(id=member_id, display_name="tester")
    result = fake.run_command(
        "omikuji", {}, member=member, channel=channel, guild=guild)
    embeds = [embed for action in result.actions
              if action.kind == "reply" and not action.ephemeral
              for embed in action.embeds]
    assert len(embeds) == 1, result.actions
    return embeds[0]


def check_slip_shape(embed: dict) -> str:
    """💡 籤の紙面（番号・和歌・項目欄・色）の形を確かめる。"""
    assert re.search(r"第[壱弐参肆伍陸漆捌玖拾百]+番",
                     embed["title"]), embed["title"]
    names = [field["name"] for field in embed["fields"]]
    assert names == FIELD_NAMES, names
    assert all(field["value"] for field in embed["fields"]), embed
    fortune = embed["fields"][0]["value"]
    assert fortune in COLORS, fortune
    assert embed["color"] == COLORS[fortune], (fortune, embed["color"])
    quote_lines = [line for line in embed["description"].split("\n")
                   if line.startswith("> ")]
    assert len(quote_lines) == 2, embed["description"]
    return fortune


def check_draw_and_redraw() -> None:
    """💡 引いた籤が保存され、同日は同じ籤が返る。"""
    fake, guild, channel = build()
    try:
        fake.set_clock(datetime(2026, 12, 30, 12, 0, tzinfo=JST))
        first = draw(fake, guild, channel, "100000000000000001")
        check_slip_shape(first)
        saved = fake.store._data[
            ("member", f"{GUILD}:100000000000000001",
             "omikuji_result")]
        assert len(saved.split("|")) == 13, saved
        second = draw(fake, guild, channel, "100000000000000001")
        assert second["title"] == first["title"], (first, second)
        assert second["fields"] == first["fields"], (first, second)
        assert "引き済み" in second["description"], second
        print("omikuji slip draw/redraw ok")
    finally:
        fake.close()


def check_old_format() -> None:
    """💡 旧形式（運勢だけ）の当日分が籤へ移り、結び案内も付く。"""
    for fortune in ("凶", "大凶"):
        fake, guild, channel = build()
        try:
            fake.set_clock(datetime(2026, 12, 30, 12, 0, tzinfo=JST))
            key = ("member", f"{GUILD}:100000000000000002")
            fake.store._data[key + ("omikuji_date",)] = "2026-12-30"
            fake.store._data[key + ("omikuji_result",)] = fortune
            embed = draw(fake, guild, channel, "100000000000000002")
            assert check_slip_shape(embed) == fortune, embed
            assert "籤は結んで" in embed["description"], embed
            saved = fake.store._data[key + ("omikuji_result",)]
            assert saved.startswith(f"{fortune}|"), saved
            assert len(saved.split("|")) == 13, saved
            again = draw(fake, guild, channel, "100000000000000002")
            assert again["fields"] == embed["fields"], (embed, again)
        finally:
            fake.close()
    print("omikuji slip old format ok")


def check_sunrise() -> None:
    """💡 初日の出も紙面付きで、AAと限定表記が残る。"""
    fake, guild, channel = build()
    try:
        fake.set_clock(datetime(2027, 1, 1, 12, 0, tzinfo=JST))
        key = ("member", f"{GUILD}:100000000000000003")
        fake.store._data[key + ("omikuji_date",)] = "2027-01-01"
        fake.store._data[key + ("omikuji_result",)] = "🌅 初日の出"
        embed = draw(fake, guild, channel, "100000000000000003")
        assert check_slip_shape(embed) == "🌅 初日の出", embed
        assert "初日の出おみくじ（元日限定）" in embed["title"], embed
        assert "年越し限定おみくじ" in embed["description"], embed
        assert "```" in embed["description"], embed
        print("omikuji slip sunrise ok")
    finally:
        fake.close()


def check_distribution() -> None:
    """💡 運勢の重み付けを多数回引いて大まかに確かめる。"""
    fake, guild, channel = build()
    try:
        fake.set_clock(datetime(2026, 12, 30, 12, 0, tzinfo=JST))
        counts: dict[str, int] = {}
        total = 400
        for index in range(total):
            embed = draw(fake, guild, channel,
                         f"100000000000001{index:03d}")
            fortune = embed["fields"][0]["value"]
            counts[fortune] = counts.get(fortune, 0) + 1
        # 💡 大吉15%・凶以下8%の範囲に大まかに収まること
        assert 0.05 < counts.get("大吉", 0) / total < 0.30, counts
        bad = counts.get("凶", 0) + counts.get("大凶", 0)
        assert bad / total < 0.20, counts
        assert counts.get("大凶", 0) <= counts.get("凶", 0), counts
        print(f"omikuji slip distribution ok: {counts}")
    finally:
        fake.close()


def main() -> None:
    """💡 全ての確認を回す。"""
    check_draw_and_redraw()
    check_old_format()
    check_sunrise()
    check_distribution()
    print("omikuji slip: ok")


if __name__ == "__main__":
    main()
