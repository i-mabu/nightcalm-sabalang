# 🧪 夜凪運営パネルの単体テスト（一時ディレクトリのダミーDBで検証）
import base64
import json
import os
import sqlite3
import tempfile
import unittest

import panel


def make_store(path, rows):
    # 💡 ダミーstore DBを作ります。rowsは field→Python値 の辞書です
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE sabalang_store (scope TEXT, scope_id TEXT, "
        "field TEXT, value TEXT, updated_at INTEGER)")
    for field_name, value in rows.items():
        conn.execute(
            "INSERT INTO sabalang_store VALUES ('guild', '111', ?, ?, 0)",
            (field_name, json.dumps(value, ensure_ascii=False)))
    conn.commit()
    conn.close()


def read_field(path, field_name):
    conn = sqlite3.connect(path)
    row = conn.execute(
        "SELECT value, updated_at FROM sabalang_store "
        "WHERE scope = 'guild' AND scope_id = '111' AND field = ?",
        (field_name,)).fetchone()
    conn.close()
    return (json.loads(row[0]), row[1]) if row else (None, None)


class PanelTestBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.tmp.name
        self.data_dir = os.path.join(root, "panel-data")
        self.store_dir = os.path.join(root, "nightcalm")
        os.makedirs(self.store_dir)
        self.cfg = panel.Config(
            data_dir=self.data_dir,
            nightcalm_data_dir=self.store_dir,
            guild_id="111",
            secret="test-secret",
            staff_roles={"yaei": "r1", "yaji": "r2", "yoimori": "r3",
                         "tsukiji": "r4", "kinji": "r5", "tsukishu": "r6"},
        )
        make_store(os.path.join(self.store_dir, "kagenui.store.db"), {
            "welcome_message": "ようこそ {user}",
            "goodbye_message": "またね",
            "sticky_messages": {
                "999": {"message": "固定文です", "message_id": "555",
                        "posting_at": 123},
            },
        })
        make_store(os.path.join(self.store_dir, "kotonoha.store.db"), {
            "ra_dictionary": {"夜凪": "よなぎ"},
            "ra_speaker": -1, "ra_speed": -1, "ra_volume": -1,
            "ra_enabled": -1,
        })
        make_store(os.path.join(self.store_dir, "tsumugikoto.store.db"), {
            "ra_dictionary": {}, "ra_speaker": 3, "ra_speed": 1.2,
            "ra_volume": 0.8, "ra_enabled": 1,
        })
        make_store(os.path.join(self.store_dir, "seito.store.db"), {
            "recruit_routes": {
                "ゲーム": {"channel_id": "777", "channel_name": "募集-ゲーム"},
                "雑談": {"channel_id": "778", "channel_name": "募集-雑談"},
            },
        })
        make_store(os.path.join(self.store_dir, "shared.db"), {
            "ops_history": {"entries": []},
        })

    def tearDown(self):
        self.tmp.cleanup()


class TestTotp(unittest.TestCase):
    def test_known_vector(self):
        # 💡 RFC 4226の既知ベクトル（時刻59秒、8桁で94287082）
        secret = base64.b32encode(b"12345678901234567890").decode("ascii")
        self.assertEqual(panel.totp_code(secret, at_time=59), "287082")

    def test_verify_window(self):
        secret = panel.new_totp_secret()
        code = panel.totp_code(secret, at_time=100000)
        self.assertTrue(panel.verify_totp(secret, code, at_time=100000))
        self.assertTrue(panel.verify_totp(secret, code, at_time=100030))
        self.assertFalse(panel.verify_totp(secret, code, at_time=100120))
        self.assertFalse(panel.verify_totp(secret, "000000", at_time=100000)
                         and code == "000000")
        self.assertFalse(panel.verify_totp(secret, "abcdef", at_time=100000))


class TestEncryption(unittest.TestCase):
    def test_roundtrip_and_tamper(self):
        cfg = panel.Config(secret="s3cret")
        stored = panel.encrypt_secret(cfg, "JBSWY3DPEHPK3PXP")
        self.assertNotIn("JBSWY3DPEHPK3PXP", stored)
        self.assertEqual(panel.decrypt_secret(cfg, stored),
                         "JBSWY3DPEHPK3PXP")
        # 💡 改ざんと鍵違いは検出します
        tampered = stored[:-4] + ("AAAA" if not stored.endswith("AAAA")
                                  else "BBBB")
        with self.assertRaises(ValueError):
            panel.decrypt_secret(cfg, tampered)
        with self.assertRaises(ValueError):
            panel.decrypt_secret(panel.Config(secret="other"), stored)


class TestRank(unittest.TestCase):
    def test_determine_rank(self):
        roles = {"yaei": "r1", "yaji": "r2", "yoimori": "r3",
                 "tsukiji": "r4", "kinji": "r5", "tsukishu": "r6"}
        self.assertEqual(panel.determine_rank([], roles), 0)
        self.assertEqual(panel.determine_rank(["r1"], roles), 1)
        self.assertEqual(panel.determine_rank(["r1", "r2"], roles), 2)
        self.assertEqual(panel.determine_rank(["r3"], roles), 3)
        self.assertEqual(panel.determine_rank(["r4"], roles), 3)
        self.assertEqual(panel.determine_rank(["r5"], roles), 4)
        self.assertEqual(panel.determine_rank(["r6"], roles), 4)
        self.assertEqual(panel.determine_rank([], roles, is_owner=True), 4)
        self.assertEqual(panel.determine_rank(["unknown"], roles), 0)


class TestDictionary(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(
            panel.parse_dictionary("夜凪=よなぎ\n\n影縫 = かげぬい \n"),
            {"夜凪": "よなぎ", "影縫": "かげぬい"})
        self.assertEqual(panel.parse_dictionary(""), {})
        self.assertEqual(panel.parse_dictionary("a=b=c"), {"a": "b=c"})

    def test_parse_errors(self):
        for bad in ("読みだけ", "=よみ", "単語=", "a=1\na=2"):
            with self.assertRaises(ValueError):
                panel.parse_dictionary(bad)


class TestStoreChange(PanelTestBase):
    def test_read_and_write_text(self):
        item = panel.find_item(self.cfg, "kagenui:welcome_message")
        self.assertEqual(panel.item_current(self.cfg, item), "ようこそ {user}")
        entry = panel.apply_change(
            self.cfg, item.key, "いらっしゃい {user}", "ようこそ {user}",
            "42", "テスト運営")
        self.assertEqual(entry["before"], "ようこそ {user}")
        self.assertEqual(entry["after"], "いらっしゃい {user}")
        self.assertEqual(entry["source"], "panel")
        value, updated_at = read_field(
            os.path.join(self.store_dir, "kagenui.store.db"),
            "welcome_message")
        self.assertEqual(value, "いらっしゃい {user}")
        self.assertGreater(updated_at, 0)

    def test_conflict_detected(self):
        # 💡 確認画面で見た値と現在値が違えば競合として止めます
        with self.assertRaises(panel.ConflictError):
            panel.apply_change(
                self.cfg, "kagenui:welcome_message", "新しい文",
                "古い見た目", "42", "テスト運営")
        value, _ = read_field(
            os.path.join(self.store_dir, "kagenui.store.db"),
            "welcome_message")
        self.assertEqual(value, "ようこそ {user}")

    def test_sticky_preserves_other_keys(self):
        item = panel.find_item(self.cfg, "sticky:999")
        self.assertEqual(panel.item_current(self.cfg, item), "固定文です")
        panel.apply_change(self.cfg, "sticky:999", "新しい固定文", "固定文です",
                           "42", "テスト運営")
        value, _ = read_field(
            os.path.join(self.store_dir, "kagenui.store.db"),
            "sticky_messages")
        self.assertEqual(value["999"]["message"], "新しい固定文")
        self.assertEqual(value["999"]["message_id"], "555")
        self.assertEqual(value["999"]["posting_at"], 123)

    def test_recruit_rename_preserves_channel(self):
        panel.apply_change(self.cfg, "recruit:ゲーム", "協力プレイ", "ゲーム",
                           "42", "テスト運営")
        value, _ = read_field(
            os.path.join(self.store_dir, "seito.store.db"), "recruit_routes")
        self.assertNotIn("ゲーム", value)
        self.assertEqual(value["協力プレイ"]["channel_id"], "777")
        self.assertEqual(list(value.keys()), ["協力プレイ", "雑談"])
        # 💡 既存ジャンル名への変更は拒否します
        with self.assertRaises(ValueError):
            panel.apply_change(self.cfg, "recruit:協力プレイ", "雑談",
                               "協力プレイ", "42", "テスト運営")

    def test_ra_values_and_validation(self):
        item = panel.find_item(self.cfg, "tsumugikoto:ra_speed")
        self.assertEqual(panel.item_current(self.cfg, item), "1.2")
        panel.apply_change(self.cfg, "kotonoha:ra_dictionary",
                           "夜凪=よなぎ\n星燈=せいとう", "夜凪=よなぎ",
                           "42", "テスト運営")
        value, _ = read_field(
            os.path.join(self.store_dir, "kotonoha.store.db"),
            "ra_dictionary")
        self.assertEqual(value, {"夜凪": "よなぎ", "星燈": "せいとう"})
        with self.assertRaises(ValueError):
            panel.apply_change(self.cfg, "kotonoha:ra_speed", "3.0", "-1",
                               "42", "テスト運営")
        with self.assertRaises(ValueError):
            panel.apply_change(self.cfg, "kotonoha:ra_enabled", "2", "-1",
                               "42", "テスト運営")

    def test_list_items_includes_dynamic(self):
        keys = [item.key for item in panel.list_items(self.cfg)]
        self.assertIn("sticky:999", keys)
        self.assertIn("recruit:ゲーム", keys)
        self.assertIn("kotonoha:ra_dictionary", keys)
        self.assertIn("tsumugikoto:ra_dictionary", keys)


class TestHistoryUndo(PanelTestBase):
    def test_history_append_and_undo(self):
        entry = panel.apply_change(
            self.cfg, "kagenui:goodbye_message", "さようなら", "またね",
            "42", "テスト運営")
        history = panel.read_history(self.cfg)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["id"], entry["id"])
        undo = panel.undo_entry(self.cfg, entry["id"], "43", "別の人")
        self.assertEqual(undo["undo_of"], entry["id"])
        self.assertEqual(undo["before"], "さようなら")
        self.assertEqual(undo["after"], "またね")
        value, _ = read_field(
            os.path.join(self.store_dir, "kagenui.store.db"),
            "goodbye_message")
        self.assertEqual(value, "またね")
        self.assertEqual(len(panel.read_history(self.cfg)), 2)

    def test_change_sends_no_channel_notice(self):
        # 💡 設定変更・取り消しでDiscordへ投稿しないことを確認します
        calls = []
        original = panel.discord_request
        panel.discord_request = lambda *args, **kwargs: calls.append(args)
        try:
            entry = panel.apply_change(
                self.cfg, "kagenui:goodbye_message", "さようなら", "またね",
                "42", "テスト運営")
            panel.undo_entry(self.cfg, entry["id"], "42", "テスト運営")
        finally:
            panel.discord_request = original
        self.assertEqual(calls, [])
        self.assertEqual(len(panel.read_history(self.cfg)), 2)

    def test_undo_recruit_rename(self):
        entry = panel.apply_change(
            self.cfg, "recruit:ゲーム", "協力プレイ", "ゲーム",
            "42", "テスト運営")
        panel.undo_entry(self.cfg, entry["id"], "42", "テスト運営")
        value, _ = read_field(
            os.path.join(self.store_dir, "seito.store.db"), "recruit_routes")
        self.assertIn("ゲーム", value)
        self.assertEqual(value["ゲーム"]["channel_id"], "777")

    def test_history_keeps_200(self):
        for i in range(205):
            panel._append_history(self.cfg, {
                "id": str(i), "ts": i, "actor_id": "1", "actor_name": "x",
                "source": "panel", "item": "kagenui:welcome_message",
                "label": "x", "before": "", "after": str(i)})
        history = panel.read_history(self.cfg)
        self.assertEqual(len(history), 200)
        self.assertEqual(history[0]["id"], "204")


class TestPanelDb(PanelTestBase):
    def test_session_idle_expiry(self):
        token = panel.create_session(self.cfg, "42", "テスト", 2)
        session = panel.get_session(self.cfg, token)
        self.assertEqual(session["rank"], 2)
        # 💡 最終操作を31分前にすると失効します
        conn = panel.panel_db(self.cfg)
        conn.execute("UPDATE panel_sessions SET last_seen = last_seen - 1860")
        conn.commit()
        conn.close()
        self.assertIsNone(panel.get_session(self.cfg, token))

    def test_rate_limit_lock(self):
        key = "totp:127.0.0.1:42"
        for _ in range(panel.RATE_LIMIT_MAX_FAILS):
            panel.rate_limit_failure(self.cfg, key)
        self.assertGreater(panel.rate_limit_locked(self.cfg, key), 0)
        panel.rate_limit_reset(self.cfg, key)
        self.assertEqual(panel.rate_limit_locked(self.cfg, key), 0)

    def test_recovery_code_single_use(self):
        panel.upsert_user(self.cfg, "42", "テスト")
        secret = panel.new_totp_secret()
        conn = panel.panel_db(self.cfg)
        conn.execute(
            "UPDATE panel_users SET totp_enc = ?, totp_enabled = 1 "
            "WHERE user_id = '42'",
            (panel.encrypt_secret(self.cfg, secret),))
        codes = panel.new_recovery_codes(10)
        for code in codes:
            conn.execute(
                "INSERT INTO panel_recovery_codes (user_id, code_hash) "
                "VALUES ('42', ?)",
                (panel.recovery_code_hash("42", code),))
        conn.commit()
        conn.close()
        self.assertTrue(panel.check_totp_or_recovery(
            self.cfg, "42", panel.totp_code(secret)))
        self.assertTrue(panel.check_totp_or_recovery(
            self.cfg, "42", codes[0]))
        # 💡 リカバリーコードは1回限りです
        self.assertFalse(panel.check_totp_or_recovery(
            self.cfg, "42", codes[0]))


class TestAuditFixes(PanelTestBase):
    def test_client_ip_uses_last_forwarded_entry(self):
        # 🛡️ 先頭（偽装可能）ではなく末尾の実IPを採用します
        self.assertEqual(
            panel.client_ip_from_headers("1.2.3.4, 203.0.113.9", "10.0.0.1"),
            "203.0.113.9")
        self.assertEqual(
            panel.client_ip_from_headers("not-an-ip", "10.0.0.1"),
            "10.0.0.1")
        self.assertEqual(panel.client_ip_from_headers("", "10.0.0.1"),
                         "10.0.0.1")

    def test_forbidden_mentions_rejected(self):
        for bad in ("@everyone こんにちは", "@here 見て",
                    "<@123456> さん", "<@&123456> の皆さん",
                    "<@!123456> さん"):
            with self.assertRaises(ValueError):
                panel.apply_change(
                    self.cfg, "kagenui:welcome_message", bad,
                    "ようこそ {user}", "42", "テスト運営")
        # 💡 チャンネルメンションは案内用に許可します
        panel.apply_change(
            self.cfg, "kagenui:welcome_message", "雑談は <#123456> へ",
            "ようこそ {user}", "42", "テスト運営")

    def test_history_failure_rolls_back_change(self):
        # 💡 履歴側が壊れていたら設定変更自体も成立しません
        shared = os.path.join(self.store_dir, "shared.db")
        conn = sqlite3.connect(shared)
        conn.execute("DROP TABLE sabalang_store")
        conn.commit()
        conn.close()
        with self.assertRaises(panel.StoreError):
            panel.apply_change(
                self.cfg, "kagenui:welcome_message", "新しい文",
                "ようこそ {user}", "42", "テスト運営")
        value, _ = read_field(
            os.path.join(self.store_dir, "kagenui.store.db"),
            "welcome_message")
        self.assertEqual(value, "ようこそ {user}")

    def test_session_absolute_expiry_and_rank_update(self):
        token = panel.create_session(self.cfg, "42", "テスト", 2)
        session = panel.get_session(self.cfg, token)
        panel.update_session_rank(self.cfg, session, 1)
        self.assertEqual(panel.get_session(self.cfg, token)["rank"], 1)
        conn = panel.panel_db(self.cfg)
        conn.execute(
            "UPDATE panel_sessions SET created_at = created_at - ?",
            (panel.SESSION_ABSOLUTE_SECONDS + 60,))
        conn.commit()
        conn.close()
        self.assertIsNone(panel.get_session(self.cfg, token))

    def test_panel_db_backup(self):
        panel.panel_db(self.cfg).close()
        dest = panel.backup_panel_db(self.cfg)
        self.assertTrue(dest and os.path.exists(dest))
        conn = sqlite3.connect(dest)
        self.assertEqual(
            conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        conn.close()


if __name__ == "__main__":
    unittest.main()
