# 📌 一時VC採番のロビー別カウンター回帰検査
"""影縫の一時VC採番がロビーごとに数えられ、ジャンルをまたいで
飛び番号にならないことを確かめる。

静的確認では、storeへ vc_counters（ロビーID→最後に使った番号）が
あり、採番と一覧表示がロビーIDをキーに引くこと、旧 vc_counter が
総数の加算以外（命名）に使われていないことを見る。
動作確認では偽Discordで2ロビーへ交互に入り、各ロビーが壱から
始まること、一覧に次に付く名前が出ること、ロビー解除・再登録後も
番号が続きから振られることを見る。

使い方:
    python scripts/test_temp_vc_counter.py
"""

from __future__ import annotations

import pathlib
import re

from sabalang.fake import FakeChannel, FakeDiscord, FakeGuild, FakeMember
from sabalang.loader import load_program

ROOT = pathlib.Path(__file__).resolve().parent.parent


# 💡 ソースの形そのものを確かめる静的確認
def check_source() -> None:
    """💡 vc_counters参照・ロビーIDキー・旧カウンター不使用を見る。"""
    source = (ROOT / "kagenui.saba").read_text(encoding="utf-8")

    # 💡 storeにロビー別カウンターがある
    assert "vc_counters: dict default {}" in source, \
        "storeにvc_countersがありません"

    # 💡 採番はロビーIDをキーに引き、書き戻す
    assert re.search(
        r"dict_get\(counters, after\.channel\.id, 0\) \+ 1", source), \
        "採番がロビーIDキーでvc_countersを引いていません"
    assert "counters[after.channel.id] = next_number" in source, \
        "採番結果をvc_countersへ書き戻していません"
    assert "guild_store.vc_counters = counters" in source, \
        "vc_countersをstoreへ保存していません"

    # 💡 一覧表示もロビーIDをキーに次番号を引く
    assert "dict_get(guild_store.vc_counters, lobby_id, 0) + 1" in source, \
        "一覧表示がロビーIDキーでvc_countersを引いていません"

    # 💡 漢数字変換は共通関数で、採番と一覧表示の両方が使う
    assert source.count("vc_numbered_name(") >= 3, \
        "vc_numbered_nameが採番と一覧表示で共用されていません"

    # 💡 ロビー解除でカウンターを消さない
    assert "dict_remove(counters" not in source, \
        "ロビー解除で採番カウンターを消しています"
    assert not re.search(r"dict_remove\([^)]*vc_counters", source), \
        "ロビー解除で採番カウンターを消しています"

    # 💡 旧vc_counterは宣言と総数の加算だけに使い、命名には使わない
    allowed = {
        "vc_counter: number default 0",
        "guild_store.vc_counter += 1",
    }
    for line in source.splitlines():
        stripped = line.strip()
        if "vc_counter" in stripped and "vc_counters" not in stripped:
            assert stripped.startswith("#") or stripped in allowed, \
                f"旧vc_counterが命名などに使われています: {stripped}"


# 💡 偽Discordで実際にロビーへ入って採番を見る動作確認
def check_behavior() -> None:
    """💡 2ロビーがそれぞれ壱から始まり、解除後も続きから振られる。"""
    program = load_program(ROOT / "kagenui.saba")
    fake = FakeDiscord(program)
    try:
        category = FakeChannel(
            id="200000000000000041", name="cat", type="category")
        lobby_a = FakeChannel(
            id="200000000000000042", name="lobby-a", type="voice",
            category=category)
        lobby_b = FakeChannel(
            id="200000000000000043", name="lobby-b", type="voice",
            category=category)
        lobby_c = FakeChannel(
            id="200000000000000044", name="lobby-c", type="voice",
            category=category)
        guild = FakeGuild(
            channels=[category, lobby_a, lobby_b, lobby_c])
        operator = FakeMember(permissions={"manage_guild"})
        for lobby, base in ((lobby_a, "甲の宴"), (lobby_b, "乙の宴")):
            fake.run_command(
                "vc-auto set",
                {"lobby": lobby, "mode": "numbered", "base": base},
                member=operator, guild=guild)
        fake.run_command(
            "vc-auto set", {"lobby": lobby_c},
            member=operator, guild=guild)
        member = FakeMember(id="100000000000000011", name="joiner")

        def join(lobby: FakeChannel) -> str:
            """💡 ロビーへ入り、新しく作られた一時VC名を返す。"""
            before_ids = {channel.id for channel in guild.channels}
            fake.dispatch_voice_state(
                member, before_channel=None, after_channel=lobby,
                guild=guild)
            created = [
                channel.name for channel in guild.channels
                if channel.id not in before_ids]
            assert len(created) == 1, \
                f"一時VCが1件作られていません: {created}"
            return created[0]

        # 💡 各ロビーは壱から始まり、相手の採番に引きずられない
        assert join(lobby_a) == "甲の宴・壱"
        assert join(lobby_b) == "乙の宴・壱"
        assert join(lobby_a) == "甲の宴・弐"

        # 💡 一覧にはロビーごとに次に付く名前が出る
        result = fake.run_command(
            "vc-auto list", {}, member=operator, guild=guild)
        descriptions = [
            embed.get("description", "")
            for action in result.actions
            for embed in action.embeds
        ]
        assert len(descriptions) == 1, descriptions
        assert "次は「甲の宴・参」" in descriptions[0], descriptions
        assert "次は「乙の宴・弐」" in descriptions[0], descriptions

        # 💡 ロビーを解除して再登録しても番号は続きから振られる
        fake.run_command(
            "vc-auto remove", {"lobby": lobby_b},
            member=operator, guild=guild)
        fake.run_command(
            "vc-auto set",
            {"lobby": lobby_b, "mode": "numbered", "base": "乙の宴"},
            member=operator, guild=guild)
        assert join(lobby_b) == "乙の宴・弐"

        # 💡 ユーザー名方式は従来どおり採番しない
        assert join(lobby_c).endswith("の部屋")

        print("temp vc counter ok")
    finally:
        fake.close()


def main() -> None:
    """💡 静的確認と動作確認を順に流す。"""
    check_source()
    check_behavior()


if __name__ == "__main__":
    main()
