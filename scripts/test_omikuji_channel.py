# 📌 おみくじ専用チャンネル制限の回帰検査
"""星燈 `/omikuji` が許可チャンネルでのみ引けることを偽Discordで確かめる。

- 許可チャンネル（env NIGHTCALM_OMIKUJI_CHANNEL_IDS）では従来どおり
  1日1回引け、結果は全員に見える形（ephemeralでない）で返る。
  同日の再実行は引き済み表示になる
- 許可外チャンネルでは引けず、許可チャンネルへの案内が本人だけに
  見える形（ephemeral）で返り、その日の分も消費されない
- env未設定の間はどこでも引けない（設定漏れで広がらない）

使い方:
    python scripts/test_omikuji_channel.py
"""

from __future__ import annotations

from datetime import datetime, timezone
import os
import pathlib

# 💡 bearer_envは実環境変数を見るため、検査用のダミーを入れておく
os.environ.setdefault("YANAGI_INTEGRATION_SECRET", "test-secret")

from sabalang.fake import FakeChannel, FakeDiscord, FakeGuild
from sabalang.loader import load_program

ROOT = pathlib.Path(__file__).resolve().parent.parent

from bot_source import read_bot_source
GUILD = "300000000000000001"
OMIKUJI_CHANNEL = "200000000000000101"
OTHER_CHANNEL = "200000000000000102"
# 💡 元日限定の「初日の出」表示で揺れないよう、通常日（JST 2026-06-15 12:00）で固定する
NORMAL_DAY = datetime(2026, 6, 15, 3, 0, tzinfo=timezone.utc)


def reply_texts(result, ephemeral: bool) -> list[str]:
    """💡 返信アクションの本文と埋め込み説明を集める。"""
    texts = []
    for action in result.actions:
        if action.kind != "reply":
            continue
        assert action.ephemeral == ephemeral, \
            f"おみくじの返信のephemeral={action.ephemeral}、期待={ephemeral}"
        texts.append(action.text)
        for embed in action.embeds:
            texts.append(embed.get("description", ""))
    return texts


def main() -> None:
    """💡 許可・許可外・未設定の3通りを確認する。"""
    seito = read_bot_source("seito.saba")
    assert '"NIGHTCALM_OMIKUJI_CHANNEL_IDS"' in seito
    omikuji = seito.split("command omikuji {", 1)[1]
    # 💡 チャンネル判定が、引き済み判定や抽選より前にある
    assert omikuji.index("omikuji_channel_denied()") < \
        omikuji.index("omikuji_date")

    guild = FakeGuild(id=GUILD, name="夜凪", channels=[
        FakeChannel(id=OMIKUJI_CHANNEL, name="omikuji"),
        FakeChannel(id=OTHER_CHANNEL, name="general"),
    ])
    environ = {
        "NIGHTCALM_ALLOWED_GUILD_IDS": GUILD,
        "YANAGI_API_BASE_URL": "https://yanagisaba.pages.dev",
        "NIGHTCALM_OMIKUJI_CHANNEL_IDS": OMIKUJI_CHANNEL,
    }
    fake = FakeDiscord(
        load_program(ROOT / "seito.saba"),
        clock=NORMAL_DAY,
        environ=environ,
    )
    try:
        other = FakeChannel(id=OTHER_CHANNEL, name="general")
        # 💡 許可外では案内だけが返り、その日の分は消費されない
        result = fake.run_command(
            "omikuji", {}, channel=other, guild=guild)
        texts = reply_texts(result, ephemeral=True)
        assert any(f"<#{OMIKUJI_CHANNEL}>" in text for text in texts), texts
        assert not any(
            action.kind == "store_set" for action in result.actions), \
            result.actions

        # 💡 許可チャンネルでは引け、結果は全員に見える
        allowed = FakeChannel(id=OMIKUJI_CHANNEL, name="omikuji")
        result = fake.run_command(
            "omikuji", {}, channel=allowed, guild=guild)
        texts = reply_texts(result, ephemeral=False)
        assert any("今日のおみくじは" in text for text in texts), texts

        # 💡 同日の再実行は引き済み表示
        result = fake.run_command(
            "omikuji", {}, channel=allowed, guild=guild)
        texts = reply_texts(result, ephemeral=False)
        assert any("引き済み" in text for text in texts), texts
    finally:
        fake.close()

    # 💡 env未設定では引けない
    environ = {
        "NIGHTCALM_ALLOWED_GUILD_IDS": GUILD,
        "YANAGI_API_BASE_URL": "https://yanagisaba.pages.dev",
    }
    fake = FakeDiscord(
        load_program(ROOT / "seito.saba"),
        clock=NORMAL_DAY,
        environ=environ,
    )
    try:
        allowed = FakeChannel(id=OMIKUJI_CHANNEL, name="omikuji")
        result = fake.run_command(
            "omikuji", {}, channel=allowed, guild=guild)
        texts = reply_texts(result, ephemeral=True)
        assert any("未設定" in text for text in texts), texts
        assert not any(
            action.kind == "store_set" for action in result.actions), \
            result.actions
    finally:
        fake.close()
    print("omikuji channel restriction: ok")


if __name__ == "__main__":
    main()
