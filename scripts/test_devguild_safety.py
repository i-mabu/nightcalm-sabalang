# 📌 開発環境鯖で実Botをテストしても本番連携と競合しないことの回帰検査
"""開発環境鯖（許可リスト追加済み）でチケット受付や月結通知先を
設定しても、本番のサイト連携と競合しないことを偽Discordで確かめる。

- 星燈のサイト問い合わせ取り込みは、envで指定した対象サーバー
  （本番）だけで走る。開発環境でチケットカテゴリーを設定しても
  サイトへ問い合わせを取りに行かず、書き戻しもしない
- 対象サーバー未指定（env漏れ）のときも取り込まず、警告を1回出す
- 月結の通知先はサーバー別設定（/notify channel）を優先し、
  未設定のサーバー（本番）は従来どおりenvの通知先へ送る
- /notify の設定変更は近侍・月主（またはサーバー管理権限）だけ

使い方:
    python scripts/test_devguild_safety.py
"""

from __future__ import annotations

import os
import pathlib

# 💡 bearer_envは実環境変数を見るため、検査用のダミーを入れておく
os.environ.setdefault("YANAGI_INTEGRATION_SECRET", "test-secret")

from sabalang.fake import FakeChannel, FakeDiscord, FakeGuild, FakeMember
from sabalang.loader import load_program

ROOT = pathlib.Path(__file__).resolve().parent.parent

from bot_source import read_bot_source
BASE = "https://yanagisaba.pages.dev"
PROD_GUILD = "300000000000000001"
DEV_GUILD = "300000000000000002"
PROD_NOTIFY = "200000000000000001"
DEV_NOTIFY = "200000000000000002"


# 💡 ソースの形そのものを確かめる静的確認
def check_source() -> None:
    """💡 ガードと優先順位がコード上にあることを見る。"""
    seito = read_bot_source("seito.saba")
    assert '"NIGHTCALM_SITE_CONTACT_GUILD_IDS"' in seito
    poll = seito.split("schedule site_contact_poll", 1)[1]
    # 💡 対象サーバー判定が、サイト取得（http_get）より前にある
    assert poll.index("contact_guild_ids contains guild.id") < \
        poll.index("http_get")
    tsuyu = (ROOT / "tsuyu.saba").read_text(encoding="utf-8")
    assert "command_group notify" in tsuyu
    # 💡 サーバー別設定がenvより先に返る（優先順位）
    target_fn = tsuyu.split("fn notify_target_id()", 1)[1]
    assert target_fn.index("guild_store.notify_channel_id") < \
        target_fn.index('env("NIGHTCALM_TSUYU_NOTIFY_CHANNEL_ID")')


# 💡 星燈: 開発環境では取り込まず、本番では従来どおり取り込む
def check_seito() -> None:
    """💡 対象外サーバーでHTTP取得・書き戻しが起きないことを見る。"""
    environ = {
        "NIGHTCALM_ALLOWED_GUILD_IDS": f"{PROD_GUILD},{DEV_GUILD}",
        "NIGHTCALM_SITE_CONTACT_GUILD_IDS": PROD_GUILD,
        "YANAGI_API_BASE_URL": BASE,
    }
    fake = FakeDiscord(load_program(ROOT / "seito.saba"), environ=environ)
    try:
        category = FakeChannel(
            id="200000000000000011", name="ticket-cat", type="category")
        dev = FakeGuild(id=DEV_GUILD, name="開発環境", channels=[category])
        prod = FakeGuild(id=PROD_GUILD, name="夜凪", channels=[category])
        # 💡 開発環境でチケット受付を設定済み・カーソルも進んだ状態にする
        fake.store._data[("guild", DEV_GUILD, "ticket_category")] = \
            category.id
        fake.store._data[("guild", DEV_GUILD, "site_contact_cursor")] = 5
        fake.store._data[("guild", PROD_GUILD, "ticket_category")] = \
            category.id
        fake.add_http_response(
            f"{BASE}/api/integration/contacts?after=0",
            json_data={"latestId": 10, "items": []})
        fake.add_http_response(
            f"{BASE}/api/integration/contacts?after=5",
            json_data={"latestId": 6, "items": [{
                "id": 6, "discordId": "100000000000000009",
                "ticketChannelId": "", "displayName": "問い合わせ者",
                "number": "C1", "category": "other", "subject": "件名",
                "body": "本文", "wantsReply": True,
                "createdAt": "2026-12-28T00:00:00+09:00"}]})

        # 💡 開発環境: サイトへ取りに行かず、チャンネルも作らない
        result = fake.dispatch_schedule("site_contact_poll", guild=dev)
        assert fake.http_requests == [], fake.http_requests
        assert not any(
            action.kind == "create_channel" for action in result.actions), \
            result.actions
        assert fake.store._data[
            ("guild", DEV_GUILD, "site_contact_cursor")] == 5

        # 💡 本番: 従来どおり取得し、初回はカーソル初期化だけする
        fake.dispatch_schedule("site_contact_poll", guild=prod)
        assert len(fake.http_requests) == 1, fake.http_requests
        assert fake.store._data[
            ("guild", PROD_GUILD, "site_contact_cursor")] == 10
    finally:
        fake.close()

    # 💡 対象サーバー未指定（env漏れ）でも取り込まず、警告を出す
    environ = {
        "NIGHTCALM_ALLOWED_GUILD_IDS": PROD_GUILD,
        "YANAGI_API_BASE_URL": BASE,
    }
    fake = FakeDiscord(load_program(ROOT / "seito.saba"), environ=environ)
    try:
        category = FakeChannel(
            id="200000000000000011", name="ticket-cat", type="category")
        prod = FakeGuild(id=PROD_GUILD, name="夜凪", channels=[category])
        fake.store._data[("guild", PROD_GUILD, "ticket_category")] = \
            category.id
        result = fake.dispatch_schedule("site_contact_poll", guild=prod)
        assert fake.http_requests == [], fake.http_requests
        assert any(
            "NIGHTCALM_SITE_CONTACT_GUILD_IDS未設定" in action.text
            for action in result.actions), result.actions
    finally:
        fake.close()


# 💡 月結: サーバー別通知先が優先され、本番はenvのまま送られる
def check_tsuyu() -> None:
    """💡 /notify の権限ガードと、両サーバーへの送信先を見る。"""
    environ = {
        "NIGHTCALM_ALLOWED_GUILD_IDS": f"{PROD_GUILD},{DEV_GUILD}",
        "YANAGI_API_BASE_URL": BASE,
        "NIGHTCALM_TSUYU_NOTIFY_CHANNEL_ID": PROD_NOTIFY,
    }
    fake = FakeDiscord(load_program(ROOT / "tsuyu.saba"), environ=environ)
    try:
        prod_channel = FakeChannel(id=PROD_NOTIFY, name="prod-notify")
        dev_channel = FakeChannel(id=DEV_NOTIFY, name="dev-notify")
        prod = FakeGuild(
            id=PROD_GUILD, name="夜凪", channels=[prod_channel])
        dev = FakeGuild(
            id=DEV_GUILD, name="開発環境", channels=[dev_channel])
        operator = FakeMember(permissions={"manage_guild"})
        member = FakeMember(id="100000000000000002", name="member")

        # 💡 権限の無いメンバーは通知先を変えられない
        fake.run_command(
            "notify channel", {"channel": dev_channel},
            member=member, guild=dev)
        assert ("guild", DEV_GUILD, "notify_channel_id") not in \
            fake.store._data

        # 💡 管理権限保持者は開発環境側だけに通知先を設定できる
        fake.run_command(
            "notify channel", {"channel": dev_channel},
            member=operator, guild=dev)
        assert fake.store._data[
            ("guild", DEV_GUILD, "notify_channel_id")] == DEV_NOTIFY
        assert ("guild", PROD_GUILD, "notify_channel_id") not in \
            fake.store._data

        for guild_id in (PROD_GUILD, DEV_GUILD):
            fake.store._data[("guild", guild_id, "application_cursor")] = 5
            fake.store._data[("guild", guild_id, "contact_cursor")] = 5
        fake.add_http_response(
            f"{BASE}/api/integration/notifications"
            "?kind=application&after=5",
            json_data={"latestId": 6, "items": [{
                "id": 6, "summary": "申請です", "number": "A1",
                "displayName": "申請者",
                "createdAt": "2026-12-28T00:00:00+09:00"}]})
        fake.add_http_response(
            f"{BASE}/api/integration/notifications?kind=contact&after=5",
            json_data={"latestId": 6, "items": [{
                "id": 6, "summary": "問い合わせです", "number": "C1",
                "displayName": "送信者", "discordId": "",
                "createdAt": "2026-12-28T00:00:00+09:00"}]})

        def sent_channel_ids(result) -> list[str]:
            return [
                action.channel.id for action in result.actions
                if action.kind == "send" and action.channel is not None]

        # 💡 開発環境: envの本番チャンネルではなく設定先へ送る
        result = fake.dispatch_schedule("site_poll", guild=dev)
        assert sent_channel_ids(result) == [DEV_NOTIFY, DEV_NOTIFY], \
            sent_channel_ids(result)

        # 💡 本番: サーバー別設定が無いので従来どおりenvの通知先へ送る
        result = fake.dispatch_schedule("site_poll", guild=prod)
        assert sent_channel_ids(result) == [PROD_NOTIFY, PROD_NOTIFY], \
            sent_channel_ids(result)

        # 💡 設定を消すと開発環境ではenvのチャンネルが無く、送らない
        fake.run_command("notify clear", {}, member=operator, guild=dev)
        requests_before = len(fake.http_requests)
        result = fake.dispatch_schedule("site_poll", guild=dev)
        assert sent_channel_ids(result) == [], sent_channel_ids(result)
        assert len(fake.http_requests) == requests_before
    finally:
        fake.close()


def main() -> None:
    """💡 静的確認と偽Discordの動作確認を順に回す。"""
    check_source()
    check_seito()
    check_tsuyu()
    print("devguild safety: ok")


if __name__ == "__main__":
    main()
