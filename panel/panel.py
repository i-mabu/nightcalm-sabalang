#!/usr/bin/env python3
# 🌙 夜凪運営用操作パネル（Discordログイン＋TOTP、文面中心設定の確認・変更）
# 💡 Python標準ライブラリのみで動作します。pip依存はありません
# 💡 設定はすべて環境変数で受けます（README.md参照）

import base64
import hashlib
import hmac
import html
import ipaddress
import json
import os
import re
import secrets
import sqlite3
import struct
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field as dc_field
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# 📌 定数
SESSION_IDLE_SECONDS = 30 * 60
# 💡 ログインからの絶対期限です（無操作期限とは別に必ず切れます）
SESSION_ABSOLUTE_SECONDS = 12 * 60 * 60
# 💡 役職ランクをDiscordへ再確認する間隔です（剥奪を反映します）
RANK_RECHECK_SECONDS = 5 * 60
# 💡 再確認に失敗し続けた場合、この猶予を超えたらセッションを切ります
RANK_RECHECK_GRACE_SECONDS = 15 * 60
FRESH_AUTH_SECONDS = 10 * 60
RATE_LIMIT_MAX_FAILS = 5
RATE_LIMIT_LOCK_SECONDS = 15 * 60
HISTORY_KEEP = 200
DISCORD_API = "https://discord.com/api/v10"

# 📌 役職キーとランク（夜衛1・夜司2・宵守/月司3・近侍/月主4）
ROLE_RANKS = {
    "yaei": 1,
    "yaji": 2,
    "yoimori": 3,
    "tsukiji": 3,
    "kinji": 4,
    "tsukishu": 4,
}
RANK_LABELS = {1: "夜衛", 2: "夜司", 3: "宵守・月司", 4: "近侍・月主"}


class StoreError(Exception):
    # 💡 store DBの読み書きに失敗したときの例外です
    pass


class ConflictError(Exception):
    # 💡 確認画面で見た値と現在の値が違う（競合）ときの例外です
    pass


# 📌 設定（環境変数）
@dataclass
class Config:
    port: int = 8795
    data_dir: str = "/data/panel"
    nightcalm_data_dir: str = "/data/nightcalm"
    client_id: str = ""
    client_secret: str = ""
    base_url: str = ""
    guild_id: str = ""
    staff_roles: dict = dc_field(default_factory=dict)
    bot_token_file: str = ""
    notify_channel_id: str = ""
    secret: str = ""
    # 💡 共有storeのファイル名です（既定は仕様どおりshared.db、配置に合わせ変更可）
    shared_db_name: str = "shared.db"

    @classmethod
    def from_env(cls):
        # 💡 環境変数から設定を読みます。壊れた値は既定値へ倒します
        try:
            port = int(os.environ.get("PANEL_PORT", "8795"))
        except ValueError:
            port = 8795
        try:
            staff_roles = json.loads(os.environ.get("PANEL_STAFF_ROLES", "{}"))
            if not isinstance(staff_roles, dict):
                staff_roles = {}
        except (ValueError, TypeError):
            staff_roles = {}
        return cls(
            port=port,
            data_dir=os.environ.get("PANEL_DATA_DIR", "/data/panel"),
            nightcalm_data_dir=os.environ.get(
                "NIGHTCALM_DATA_DIR", "/data/nightcalm"),
            client_id=os.environ.get("DISCORD_CLIENT_ID", "").strip(),
            client_secret=os.environ.get("DISCORD_CLIENT_SECRET", "").strip(),
            base_url=os.environ.get("PANEL_BASE_URL", "").strip().rstrip("/"),
            guild_id=os.environ.get("PANEL_GUILD_ID", "").strip(),
            staff_roles={str(k): str(v) for k, v in staff_roles.items()},
            bot_token_file=os.environ.get("PANEL_BOT_TOKEN_FILE", "").strip(),
            notify_channel_id=os.environ.get(
                "PANEL_NOTIFY_CHANNEL_ID", "").strip(),
            secret=os.environ.get("PANEL_SECRET", ""),
            shared_db_name=os.environ.get(
                "PANEL_SHARED_DB_NAME", "shared.db").strip() or "shared.db",
        )

    def missing_settings(self):
        # 💡 ログインに必要な未設定項目の名前一覧を返します（値は出しません）
        missing = []
        if not self.client_id:
            missing.append("DISCORD_CLIENT_ID")
        if not self.client_secret:
            missing.append("DISCORD_CLIENT_SECRET")
        if not self.base_url:
            missing.append("PANEL_BASE_URL")
        if not self.guild_id:
            missing.append("PANEL_GUILD_ID")
        if not self.secret:
            missing.append("PANEL_SECRET")
        if not self.bot_token():
            missing.append("PANEL_BOT_TOKEN_FILE（DISCORD_TOKEN）")
        return missing

    def oauth_ready(self):
        return not self.missing_settings()

    def bot_token(self):
        # 🔐 Botトークンをenvファイルから読みます。値はログへ出しません
        if not self.bot_token_file:
            return ""
        try:
            with open(self.bot_token_file, "r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if line.startswith("DISCORD_TOKEN="):
                        value = line.split("=", 1)[1].strip()
                        return value.strip('"').strip("'")
        except OSError:
            return ""
        return ""

    def panel_db_path(self):
        return os.path.join(self.data_dir, "panel.db")

    def store_db_path(self, filename):
        return os.path.join(self.nightcalm_data_dir, filename)


# 📌 暗号化（PANEL_SECRETから鍵を導出、HMACキーストリームXOR＋MACで認証付き）
def _derive_key(secret, purpose):
    return hashlib.sha256(
        ("yanagi-panel|" + purpose + "|" + secret).encode("utf-8")).digest()


def encrypt_secret(cfg, plaintext):
    # 🔐 平文を暗号化して "v1:<base64>" 形式で返します
    enc_key = _derive_key(cfg.secret, "totp-enc")
    mac_key = _derive_key(cfg.secret, "totp-mac")
    nonce = secrets.token_bytes(16)
    data = plaintext.encode("utf-8")
    stream = b""
    counter = 0
    while len(stream) < len(data):
        stream += hmac.new(
            enc_key, nonce + struct.pack(">I", counter),
            hashlib.sha256).digest()
        counter += 1
    cipher = bytes(a ^ b for a, b in zip(data, stream))
    mac = hmac.new(mac_key, nonce + cipher, hashlib.sha256).digest()
    return "v1:" + base64.b64encode(nonce + mac + cipher).decode("ascii")


def decrypt_secret(cfg, stored):
    # 🔐 暗号文を復号します。改ざん・鍵違いはValueErrorにします
    if not stored or not stored.startswith("v1:"):
        raise ValueError("暗号文の形式が不正です")
    raw = base64.b64decode(stored[3:].encode("ascii"))
    if len(raw) < 48:
        raise ValueError("暗号文が短すぎます")
    nonce, mac, cipher = raw[:16], raw[16:48], raw[48:]
    mac_key = _derive_key(cfg.secret, "totp-mac")
    expected = hmac.new(mac_key, nonce + cipher, hashlib.sha256).digest()
    if not hmac.compare_digest(mac, expected):
        raise ValueError("暗号文の認証に失敗しました")
    enc_key = _derive_key(cfg.secret, "totp-enc")
    stream = b""
    counter = 0
    while len(stream) < len(cipher):
        stream += hmac.new(
            enc_key, nonce + struct.pack(">I", counter),
            hashlib.sha256).digest()
        counter += 1
    return bytes(a ^ b for a, b in zip(cipher, stream)).decode("utf-8")


# 📌 TOTP（RFC 6238、SHA1・30秒・6桁）
def new_totp_secret():
    # 💡 160ビットのシークレットをbase32文字列で作ります
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii")


def totp_code(secret_b32, at_time=None):
    # 💡 指定時刻の6桁コードを返します
    if at_time is None:
        at_time = time.time()
    key = base64.b32decode(secret_b32.upper())
    counter = int(at_time // 30)
    digest = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return "%06d" % (value % 1000000)


def verify_totp(secret_b32, code, at_time=None):
    # 💡 前後1ステップのずれを許して検証します
    code = (code or "").strip().replace(" ", "")
    if not re.fullmatch(r"\d{6}", code):
        return False
    if at_time is None:
        at_time = time.time()
    for shift in (-30, 0, 30):
        if hmac.compare_digest(totp_code(secret_b32, at_time + shift), code):
            return True
    return False


def otpauth_uri(secret_b32, username):
    # 💡 認証アプリ登録用のotpauth URIを作ります
    label = urllib.parse.quote("夜凪運営パネル:" + username)
    query = urllib.parse.urlencode({
        "secret": secret_b32,
        "issuer": "夜凪運営パネル",
        "algorithm": "SHA1",
        "digits": "6",
        "period": "30",
    })
    return "otpauth://totp/%s?%s" % (label, query)


# 📌 リカバリーコード
RECOVERY_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def new_recovery_codes(count=10):
    # 💡 「XXXX-XXXX」形式のリカバリーコードを発行します
    codes = []
    for _ in range(count):
        raw = "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(8))
        codes.append(raw[:4] + "-" + raw[4:])
    return codes


def recovery_code_hash(user_id, code):
    # 🔐 リカバリーコードはハッシュだけ保存します
    normalized = (code or "").strip().upper().replace("-", "").replace(" ", "")
    return hashlib.sha256(
        ("recovery|" + str(user_id) + "|" + normalized).encode("utf-8")
    ).hexdigest()


# 📌 ランク判定
def determine_rank(member_role_ids, staff_roles, is_owner=False):
    # 💡 保有ロールから最高ランクを返します。運営でなければ0です
    if is_owner:
        return 4
    roles = set(str(r) for r in (member_role_ids or []))
    rank = 0
    for key, role_id in (staff_roles or {}).items():
        if role_id and str(role_id) in roles:
            rank = max(rank, ROLE_RANKS.get(key, 0))
    return rank


# 📌 パネルDB（ユーザー・セッション・監査・レート制限）
def panel_db(cfg):
    os.makedirs(cfg.data_dir, exist_ok=True)
    conn = sqlite3.connect(cfg.panel_db_path(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS panel_users (
            user_id TEXT PRIMARY KEY,
            username TEXT NOT NULL DEFAULT '',
            totp_enc TEXT NOT NULL DEFAULT '',
            totp_enabled INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS panel_recovery_codes (
            user_id TEXT NOT NULL,
            code_hash TEXT NOT NULL,
            used INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (user_id, code_hash)
        );
        CREATE TABLE IF NOT EXISTS panel_sessions (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            username TEXT NOT NULL DEFAULT '',
            rank INTEGER NOT NULL DEFAULT 0,
            csrf TEXT NOT NULL DEFAULT '',
            created_at INTEGER NOT NULL DEFAULT 0,
            last_seen INTEGER NOT NULL DEFAULT 0,
            totp_verified_at INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS panel_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts INTEGER NOT NULL,
            user_id TEXT NOT NULL DEFAULT '',
            action TEXT NOT NULL,
            detail TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS panel_rate_limits (
            key TEXT PRIMARY KEY,
            fail_count INTEGER NOT NULL DEFAULT 0,
            locked_until INTEGER NOT NULL DEFAULT 0,
            updated_at INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS panel_oauth_states (
            state TEXT PRIMARY KEY,
            verifier TEXT NOT NULL,
            created_at INTEGER NOT NULL
        );
        """
    )
    # 💡 既存DBへの列追加です（役職再確認時刻、無ければ足します）
    columns = [row[1] for row in
               conn.execute("PRAGMA table_info(panel_sessions)")]
    if "rank_checked_at" not in columns:
        conn.execute(
            "ALTER TABLE panel_sessions "
            "ADD COLUMN rank_checked_at INTEGER NOT NULL DEFAULT 0")
        conn.commit()
    return conn


def backup_panel_db(cfg, keep=7):
    # 💡 起動時にpanel.dbの整合性スナップショットを日付単位で残します
    try:
        source_path = cfg.panel_db_path()
        if not os.path.exists(source_path):
            return None
        backup_dir = os.path.join(cfg.data_dir, "backup")
        os.makedirs(backup_dir, exist_ok=True)
        stamp = time.strftime("%Y%m%d", time.localtime())
        dest_path = os.path.join(backup_dir, "panel-%s.db" % stamp)
        if os.path.exists(dest_path):
            return dest_path
        source = sqlite3.connect(
            "file:%s?mode=ro" % urllib.parse.quote(source_path), uri=True)
        try:
            dest = sqlite3.connect(dest_path)
            try:
                source.backup(dest)
            finally:
                dest.close()
        finally:
            source.close()
        backups = sorted(
            name for name in os.listdir(backup_dir)
            if name.startswith("panel-") and name.endswith(".db"))
        for name in backups[:-keep] if len(backups) > keep else []:
            os.remove(os.path.join(backup_dir, name))
        return dest_path
    except (OSError, sqlite3.Error):
        return None


def log_audit(cfg, user_id, action, detail=""):
    # 💡 監査ログを記録します。失敗しても本処理は止めません
    try:
        conn = panel_db(cfg)
        try:
            conn.execute(
                "INSERT INTO panel_audit (ts, user_id, action, detail) "
                "VALUES (?, ?, ?, ?)",
                (int(time.time()), str(user_id or ""), action,
                 str(detail)[:1000]))
            conn.commit()
        finally:
            conn.close()
    except sqlite3.Error:
        pass


def rate_limit_locked(cfg, key):
    # 💡 ロック中なら解除までの秒数を、そうでなければ0を返します
    conn = panel_db(cfg)
    try:
        row = conn.execute(
            "SELECT locked_until FROM panel_rate_limits WHERE key = ?",
            (key,)).fetchone()
    finally:
        conn.close()
    if row and row["locked_until"] > time.time():
        return int(row["locked_until"] - time.time())
    return 0


def rate_limit_failure(cfg, key):
    # 💡 失敗を数え、規定回数で15分ロックします
    now = int(time.time())
    conn = panel_db(cfg)
    try:
        row = conn.execute(
            "SELECT fail_count FROM panel_rate_limits WHERE key = ?",
            (key,)).fetchone()
        count = (row["fail_count"] if row else 0) + 1
        locked_until = now + RATE_LIMIT_LOCK_SECONDS \
            if count >= RATE_LIMIT_MAX_FAILS else 0
        conn.execute(
            "INSERT INTO panel_rate_limits (key, fail_count, locked_until,"
            " updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET fail_count = excluded.fail_count,"
            " locked_until = excluded.locked_until,"
            " updated_at = excluded.updated_at",
            (key, count, locked_until, now))
        conn.commit()
    finally:
        conn.close()


def rate_limit_reset(cfg, key):
    conn = panel_db(cfg)
    try:
        conn.execute("DELETE FROM panel_rate_limits WHERE key = ?", (key,))
        conn.commit()
    finally:
        conn.close()


def create_session(cfg, user_id, username, rank):
    # 🔐 サーバー側セッションを作り、生トークンはCookie用にだけ返します
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = int(time.time())
    conn = panel_db(cfg)
    try:
        conn.execute(
            "INSERT INTO panel_sessions (token_hash, user_id, username, rank,"
            " csrf, created_at, last_seen, totp_verified_at,"
            " rank_checked_at) VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)",
            (token_hash, str(user_id), username, rank,
             secrets.token_urlsafe(24), now, now, now))
        conn.commit()
    finally:
        conn.close()
    return token


def get_session(cfg, token):
    # 💡 無操作30分で失効させ、生きていれば最終操作時刻を更新します
    if not token:
        return None
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = int(time.time())
    conn = panel_db(cfg)
    try:
        row = conn.execute(
            "SELECT * FROM panel_sessions WHERE token_hash = ?",
            (token_hash,)).fetchone()
        if row is None:
            return None
        if now - row["created_at"] > SESSION_ABSOLUTE_SECONDS \
                or now - row["last_seen"] > SESSION_IDLE_SECONDS:
            conn.execute(
                "DELETE FROM panel_sessions WHERE token_hash = ?",
                (token_hash,))
            conn.commit()
            return None
        if now - row["last_seen"] > 60:
            conn.execute(
                "UPDATE panel_sessions SET last_seen = ? WHERE token_hash = ?",
                (now, token_hash))
            conn.commit()
        session = dict(row)
        session["token_hash"] = token_hash
        return session
    finally:
        conn.close()


def update_session_verified(cfg, session):
    # 💡 TOTP確認済み時刻を今に更新します（変更操作の10分窓の起点）
    now = int(time.time())
    conn = panel_db(cfg)
    try:
        conn.execute(
            "UPDATE panel_sessions SET totp_verified_at = ?, last_seen = ? "
            "WHERE token_hash = ?",
            (now, now, session["token_hash"]))
        conn.commit()
    finally:
        conn.close()
    session["totp_verified_at"] = now


def update_session_rank(cfg, session, rank):
    # 💡 再確認した役職ランクと確認時刻をセッションへ反映します
    now = int(time.time())
    conn = panel_db(cfg)
    try:
        conn.execute(
            "UPDATE panel_sessions SET rank = ?, rank_checked_at = ? "
            "WHERE token_hash = ?",
            (rank, now, session["token_hash"]))
        conn.commit()
    finally:
        conn.close()
    session["rank"] = rank
    session["rank_checked_at"] = now


def destroy_session_by_hash(cfg, token_hash):
    conn = panel_db(cfg)
    try:
        conn.execute(
            "DELETE FROM panel_sessions WHERE token_hash = ?", (token_hash,))
        conn.commit()
    finally:
        conn.close()


def destroy_session(cfg, token):
    if not token:
        return
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    conn = panel_db(cfg)
    try:
        conn.execute(
            "DELETE FROM panel_sessions WHERE token_hash = ?", (token_hash,))
        conn.commit()
    finally:
        conn.close()


# 📌 nightcalm store（SQLite、sabalang_storeテーブル）への読み書き
def _store_connect(cfg, filename, readonly=False):
    path = cfg.store_db_path(filename)
    if readonly:
        if not os.path.exists(path):
            raise StoreError("データファイルが見つかりません: " + filename)
        conn = sqlite3.connect(
            "file:%s?mode=ro" % urllib.parse.quote(path), uri=True, timeout=10)
    else:
        if not os.path.exists(path):
            raise StoreError("データファイルが見つかりません: " + filename)
        conn = sqlite3.connect(path, timeout=10)
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def store_read_field(cfg, filename, field_name, default=None):
    # 💡 guild scopeの1フィールドをJSONとして読みます。行がなければ既定値です
    conn = _store_connect(cfg, filename, readonly=True)
    try:
        row = conn.execute(
            "SELECT value FROM sabalang_store "
            "WHERE scope = 'guild' AND scope_id = ? AND field = ?",
            (cfg.guild_id, field_name)).fetchone()
    except sqlite3.Error as exc:
        raise StoreError("設定の読み取りに失敗しました: " + str(exc))
    finally:
        conn.close()
    if row is None:
        return default
    try:
        return json.loads(row[0])
    except (ValueError, TypeError):
        raise StoreError("設定データの形式が壊れています: " + field_name)


def _store_write_field(conn, cfg, field_name, value):
    # 💡 トランザクション内で1フィールドを書き、updated_atを更新します
    encoded = json.dumps(value, ensure_ascii=False)
    now = int(time.time())
    cur = conn.execute(
        "UPDATE sabalang_store SET value = ?, updated_at = ? "
        "WHERE scope = 'guild' AND scope_id = ? AND field = ?",
        (encoded, now, cfg.guild_id, field_name))
    if cur.rowcount == 0:
        conn.execute(
            "INSERT INTO sabalang_store (scope, scope_id, field, value,"
            " updated_at) VALUES ('guild', ?, ?, ?, ?)",
            (cfg.guild_id, field_name, encoded, now))


# 📌 設定項目の定義
@dataclass
class Item:
    key: str
    bot: str
    label: str
    desc: str
    db_file: str
    field: str
    kind: str  # text / dictionary / int / float / select / sticky / recruit
    subkey: str = ""
    minimum: float = None
    maximum: float = None
    default: object = None


def _ra_items(bot_key, bot_label, db_file):
    # 💡 言ノ葉・紡言に共通の読み上げ設定5項目を作ります
    return [
        Item(bot_key + ":ra_dictionary", bot_label, "読み上げ辞書",
             "単語の読み方を直します。1行に「単語=読み」と書いてください。",
             db_file, "ra_dictionary", "dictionary", default={}),
        Item(bot_key + ":ra_speaker", bot_label, "読み上げの声（話者番号）",
             "声の番号です。-1にすると既定の声になります。",
             db_file, "ra_speaker", "int", minimum=-1, maximum=999,
             default=-1),
        Item(bot_key + ":ra_speed", bot_label, "読み上げの速さ",
             "0.5〜2.0で指定します。-1にすると既定の速さになります。",
             db_file, "ra_speed", "float", minimum=0.5, maximum=2.0,
             default=-1),
        Item(bot_key + ":ra_volume", bot_label, "読み上げの音量",
             "0〜2で指定します。-1にすると既定の音量になります。",
             db_file, "ra_volume", "float", minimum=0.0, maximum=2.0,
             default=-1),
        Item(bot_key + ":ra_enabled", bot_label, "自動読み上げの既定",
             "新しく読み上げを始めたとき、自動で読むかどうかです。",
             db_file, "ra_enabled", "select", default=-1),
    ]


def base_items():
    # 💡 常に表示する基本項目の一覧です（固定文・募集ジャンルは動的に追加）
    return [
        Item("kagenui:welcome_message", "影縫", "新しい人が来たときのあいさつ文",
             "新しいメンバーが参加したときに送る文です。"
             "{user}と書くと、その人の名前（メンション）に置き換わります。",
             "kagenui.store.db", "welcome_message", "text", default=""),
        Item("kagenui:goodbye_message", "影縫", "人が抜けたときの文",
             "メンバーが退出したときに送る文です。"
             "{user}と書くと、その人の名前に置き換わります。",
             "kagenui.store.db", "goodbye_message", "text", default=""),
    ] + _ra_items("kotonoha", "言ノ葉", "kotonoha.store.db") \
        + _ra_items("tsumugikoto", "紡言", "tsumugikoto.store.db")


def list_items(cfg):
    # 💡 基本項目＋固定文（チャンネルごと）＋募集ジャンルを集めます
    items = base_items()
    try:
        stickies = store_read_field(
            cfg, "kagenui.store.db", "sticky_messages", default={}) or {}
        if isinstance(stickies, dict):
            for channel_id, entry in stickies.items():
                name = ""
                if isinstance(entry, dict):
                    name = str(entry.get("channel_name")
                               or entry.get("name") or "")
                label = "固定文（%s）" % (name or ("チャンネル " + channel_id))
                items.append(Item(
                    "sticky:" + str(channel_id), "影縫", label,
                    "このチャンネルの一番下に固定表示される文です。",
                    "kagenui.store.db", "sticky_messages", "sticky",
                    subkey=str(channel_id), default={}))
    except StoreError:
        pass
    try:
        routes = store_read_field(
            cfg, "seito.store.db", "recruit_routes", default={}) or {}
        if isinstance(routes, dict):
            for genre, entry in routes.items():
                channel_name = ""
                if isinstance(entry, dict):
                    channel_name = str(entry.get("channel_name") or "")
                desc = "募集のジャンル名です。投稿先チャンネルは変わりません。"
                if channel_name:
                    desc += "（投稿先: " + channel_name + "）"
                items.append(Item(
                    "recruit:" + str(genre), "星燈",
                    "募集ジャンル名「" + str(genre) + "」", desc,
                    "seito.store.db", "recruit_routes", "recruit",
                    subkey=str(genre), default={}))
    except StoreError:
        pass
    return items


def find_item(cfg, key):
    # 💡 項目キーから項目定義を復元します。未知のキーはNoneです
    for item in base_items():
        if item.key == key:
            return item
    if key.startswith("sticky:"):
        channel_id = key[len("sticky:"):]
        if channel_id:
            return Item(key, "影縫", "固定文（チャンネル " + channel_id + "）",
                        "このチャンネルの一番下に固定表示される文です。",
                        "kagenui.store.db", "sticky_messages", "sticky",
                        subkey=channel_id, default={})
    if key.startswith("recruit:"):
        genre = key[len("recruit:"):]
        if genre:
            return Item(key, "星燈", "募集ジャンル名「" + genre + "」",
                        "募集のジャンル名です。投稿先チャンネルは変わりません。",
                        "seito.store.db", "recruit_routes", "recruit",
                        subkey=genre, default={})
    return None


# 📌 辞書（単語=読み）の行単位パース
def parse_dictionary(text):
    # 💡 「単語=読み」の行一覧を辞書へ変換します。不正な行はValueErrorです
    result = {}
    for lineno, raw_line in enumerate((text or "").splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        if "=" not in line:
            raise ValueError(
                "%d行目に「=」がありません。「単語=読み」の形で書いてください。"
                % lineno)
        word, reading = line.split("=", 1)
        word = word.strip()
        reading = reading.strip()
        if not word or not reading:
            raise ValueError(
                "%d行目の単語か読みが空です。「単語=読み」の形で書いてください。"
                % lineno)
        if word in result:
            raise ValueError("「%s」が重複しています。1行にまとめてください。"
                             % word)
        result[word] = reading
    if len(result) > 500:
        raise ValueError("辞書は500件までです。")
    return result


def dictionary_to_text(dictionary):
    if not isinstance(dictionary, dict):
        return ""
    return "\n".join("%s=%s" % (k, v) for k, v in dictionary.items())


# 📌 項目の現在値（表示文字列）と検証
def _field_value(cfg, item):
    value = store_read_field(cfg, item.db_file, item.field,
                             default=item.default)
    return item.default if value is None else value


def item_current(cfg, item):
    # 💡 項目の現在値を、フォーム・履歴で使う表示文字列で返します
    value = _field_value(cfg, item)
    if item.kind == "text":
        return value if isinstance(value, str) else str(value)
    if item.kind == "dictionary":
        return dictionary_to_text(value)
    if item.kind in ("int", "select"):
        try:
            return str(int(value))
        except (TypeError, ValueError):
            return str(item.default)
    if item.kind == "float":
        try:
            number = float(value)
        except (TypeError, ValueError):
            return str(item.default)
        return "-1" if number == -1 else ("%g" % number)
    if item.kind == "sticky":
        if isinstance(value, dict):
            entry = value.get(item.subkey)
            if isinstance(entry, dict):
                return str(entry.get("message", ""))
        raise StoreError("この固定文は見つかりません（削除された可能性）")
    if item.kind == "recruit":
        if isinstance(value, dict) and item.subkey in value:
            return item.subkey
        raise ConflictError("このジャンル名は既に変わっています")
    raise StoreError("未知の項目種別です")


# 🛡️ 全体通知・ユーザー/ロールメンションは文面へ入れられません
# 💡 チャンネルメンション（<#id>）は案内用に使えるため許可します
FORBIDDEN_MENTION_RE = re.compile(r"@(everyone|here)\b|<@[!&]?\d+>")


def reject_forbidden_mentions(text):
    if FORBIDDEN_MENTION_RE.search(text or ""):
        raise ValueError(
            "@everyone・@here・ユーザー/ロールメンションは文面に"
            "入れられません（全体通知を防ぐため）。")


def validate_item_value(item, text):
    # 💡 入力を検証し、正規化した表示文字列を返します。不正はValueErrorです
    text = "" if text is None else str(text)
    if item.kind == "text":
        reject_forbidden_mentions(text)
        if len(text) > 2000:
            raise ValueError("文は2000文字までです。")
        return text
    if item.kind == "sticky":
        reject_forbidden_mentions(text)
        if not text.strip():
            raise ValueError("固定文を空にはできません。")
        if len(text) > 2000:
            raise ValueError("文は2000文字までです。")
        return text
    if item.kind == "dictionary":
        reject_forbidden_mentions(text)
        return dictionary_to_text(parse_dictionary(text))
    if item.kind == "int":
        try:
            number = int(text.strip())
        except ValueError:
            raise ValueError("整数で入力してください。")
        if number < item.minimum or number > item.maximum:
            raise ValueError("%d〜%dの範囲で入力してください。"
                             % (item.minimum, item.maximum))
        return str(number)
    if item.kind == "float":
        try:
            number = float(text.strip())
        except ValueError:
            raise ValueError("数値で入力してください（例: 1.2）。")
        if number == -1:
            return "-1"
        if number < item.minimum or number > item.maximum:
            raise ValueError(
                "-1（既定）か、%g〜%gの範囲で入力してください。"
                % (item.minimum, item.maximum))
        return "%g" % number
    if item.kind == "select":
        if text.strip() not in ("-1", "0", "1"):
            raise ValueError("選択肢から選んでください。")
        return text.strip()
    if item.kind == "recruit":
        reject_forbidden_mentions(text)
        name = text.strip()
        if not name:
            raise ValueError("ジャンル名を空にはできません。")
        if len(name) > 50:
            raise ValueError("ジャンル名は50文字までです。")
        return name
    raise ValueError("未知の項目種別です")


def format_display(item, display):
    # 💡 履歴・差分画面向けに、表示文字列を分かりやすい表記へ直します
    if item is not None and item.kind == "select":
        return {"-1": "既定に従う（-1）", "0": "オフ（0）",
                "1": "オン（1）"}.get(display, display)
    if display == "":
        return "（空）"
    return display


def _new_field_value(cfg, item, current_field, new_display):
    # 💡 表示文字列から、storeへ書くフィールド全体の値を作ります
    if item.kind == "text":
        return new_display
    if item.kind == "dictionary":
        return parse_dictionary(new_display)
    if item.kind in ("int", "select"):
        return int(new_display)
    if item.kind == "float":
        number = float(new_display)
        return -1 if number == -1 else number
    if item.kind == "sticky":
        # 💡 messageだけ書き換え、他のキー（message_id等）は保持します
        stickies = dict(current_field) if isinstance(current_field, dict) \
            else {}
        entry = dict(stickies.get(item.subkey) or {})
        entry["message"] = new_display
        stickies[item.subkey] = entry
        return stickies
    if item.kind == "recruit":
        # 💡 ジャンル名（キー）だけ変え、channel_id等は保持します。順序も維持
        routes = current_field if isinstance(current_field, dict) else {}
        if new_display != item.subkey and new_display in routes:
            raise ValueError(
                "ジャンル名「%s」は既にあります。" % new_display)
        rebuilt = {}
        for genre, entry in routes.items():
            rebuilt[new_display if genre == item.subkey else genre] = entry
        return rebuilt
    raise StoreError("未知の項目種別です")


# 📌 変更履歴（shared.db の ops_history、コマンド側と共通）
def read_history(cfg):
    # 💡 履歴エントリ一覧を新しい順で返します
    try:
        value = store_read_field(cfg, cfg.shared_db_name, "ops_history",
                                 default={"entries": []})
    except StoreError:
        return []
    entries = value.get("entries") if isinstance(value, dict) else None
    if not isinstance(entries, list):
        return []
    return list(reversed(entries))


def _history_entries_from_row(row):
    # 💡 ops_historyの行からentries一覧を取り出します（壊れていれば空）
    if row is None:
        return []
    try:
        parsed = json.loads(row[0])
    except (ValueError, TypeError):
        return []
    if isinstance(parsed, dict) and isinstance(parsed.get("entries"), list):
        return parsed["entries"]
    return []


def _append_history_in_txn(conn, cfg, entry, schema="main"):
    # 💡 呼び出し側のトランザクション内で履歴へ1件追加します
    # 💡 schemaはATTACH先（shared）の指定に使います。値は固定文字列のみです
    row = conn.execute(
        "SELECT value FROM %s.sabalang_store WHERE scope = 'guild' "
        "AND scope_id = ? AND field = 'ops_history'" % schema,
        (cfg.guild_id,)).fetchone()
    entries = _history_entries_from_row(row)
    entries.append(entry)
    entries = entries[-HISTORY_KEEP:]
    encoded = json.dumps({"entries": entries}, ensure_ascii=False)
    now = int(time.time())
    cur = conn.execute(
        "UPDATE %s.sabalang_store SET value = ?, updated_at = ? "
        "WHERE scope = 'guild' AND scope_id = ? AND field = 'ops_history'"
        % schema,
        (encoded, now, cfg.guild_id))
    if cur.rowcount == 0:
        conn.execute(
            "INSERT INTO %s.sabalang_store (scope, scope_id, field, value,"
            " updated_at) VALUES ('guild', ?, 'ops_history', ?, ?)" % schema,
            (cfg.guild_id, encoded, now))


def _append_history(cfg, entry):
    # 💡 履歴へ1件追加し、最新200件だけ保持します（単独利用時）
    conn = _store_connect(cfg, cfg.shared_db_name)
    try:
        conn.execute("BEGIN IMMEDIATE")
        _append_history_in_txn(conn, cfg, entry)
        conn.commit()
    except sqlite3.Error as exc:
        conn.rollback()
        raise StoreError("履歴の記録に失敗しました: " + str(exc))
    finally:
        conn.close()


# 📌 Discord API（役職確認・通知）
def discord_request(cfg, method, path, token, bot=True, payload=None,
                    form=None):
    # 💡 Discord APIを呼び、JSONを返します。失敗はStoreErrorにします
    url = DISCORD_API + path
    data = None
    headers = {"Authorization": ("Bot " if bot else "Bearer ") + token,
               "User-Agent": "yanagi-ops-panel/1.0"}
    if form is not None:
        data = urllib.parse.urlencode(form).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        headers.pop("Authorization", None)
    elif payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers,
                                     method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            body = response.read().decode("utf-8")
            return json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        raise StoreError("Discord APIエラー（%d）" % exc.code)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise StoreError("Discordへの接続に失敗しました: " + str(exc))


def fetch_member_rank(cfg, user_id):
    # 💡 Botトークンでギルドメンバーを引き、現在の役職ランクを返します
    member = discord_request(
        cfg, "GET", "/guilds/%s/members/%s" % (cfg.guild_id, user_id),
        cfg.bot_token())
    is_owner = False
    try:
        guild = discord_request(
            cfg, "GET", "/guilds/" + cfg.guild_id, cfg.bot_token())
        is_owner = str(guild.get("owner_id", "")) == str(user_id)
    except StoreError:
        pass
    return determine_rank(member.get("roles") or [], cfg.staff_roles,
                          is_owner=is_owner)


def notify_change(cfg, entry):
    # 💡 通知チャンネルへメンションなしで投稿します。失敗は監査ログへ残します
    if not cfg.notify_channel_id or not cfg.bot_token():
        return
    before = entry["before"][:400] or "（空）"
    after = entry["after"][:400] or "（空）"
    content = (
        "🛠️ 運営パネルで設定を変更しました\n"
        "項目: %s\n変更した人: %s\n変更前: %s\n変更後: %s"
        % (entry["label"], entry["actor_name"], before, after))
    try:
        discord_request(
            cfg, "POST",
            "/channels/%s/messages" % cfg.notify_channel_id,
            cfg.bot_token(),
            payload={"content": content[:1900],
                     "allowed_mentions": {"parse": []}})
    except StoreError as exc:
        log_audit(cfg, entry["actor_id"], "notify_failure", str(exc))


# 📌 設定変更の適用（競合チェック＋書き込み＋履歴＋通知）
def apply_change(cfg, item_key, new_display, expected_display,
                 actor_id, actor_name, undo_of=None, notify=True):
    # 💡 現在値を再読して競合を検出し、トランザクションで書き換えます
    item = find_item(cfg, item_key)
    if item is None:
        raise ValueError("未知の項目です: " + item_key)
    new_display = validate_item_value(item, new_display)
    # 💡 履歴用shared.dbをATTACHし、設定変更と履歴記録を
    # 💡 同一トランザクションで成立させます（片方だけ残りません）
    shared_path = cfg.store_db_path(cfg.shared_db_name)
    if not os.path.exists(shared_path):
        raise StoreError("データファイルが見つかりません: "
                         + cfg.shared_db_name)
    conn = _store_connect(cfg, item.db_file)
    try:
        conn.execute("ATTACH DATABASE ? AS shared", (shared_path,))
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT value FROM sabalang_store WHERE scope = 'guild' "
            "AND scope_id = ? AND field = ?",
            (cfg.guild_id, item.field)).fetchone()
        if row is None:
            current_field = item.default
        else:
            try:
                current_field = json.loads(row[0])
            except (ValueError, TypeError):
                raise StoreError("設定データの形式が壊れています")
            if current_field is None:
                current_field = item.default
        # 💡 トランザクション内の現在値で表示文字列を作り、版チェックします
        current_display = _display_from_field(item, current_field)
        if expected_display is not None \
                and current_display != expected_display:
            raise ConflictError(
                "確認画面で見た値と現在の値が違います。"
                "他の人が先に変更した可能性があります。")
        new_field = _new_field_value(cfg, item, current_field, new_display)
        _store_write_field(conn, cfg, item.field, new_field)
        entry = {
            "id": uuid.uuid4().hex,
            "ts": int(time.time()),
            "actor_id": str(actor_id),
            "actor_name": str(actor_name),
            "source": "panel",
            "item": item_key,
            "label": item.label,
            "before": current_display,
            "after": new_display,
        }
        if undo_of:
            entry["undo_of"] = str(undo_of)
        _append_history_in_txn(conn, cfg, entry, schema="shared")
        conn.commit()
    except (ConflictError, ValueError, StoreError):
        conn.rollback()
        raise
    except sqlite3.Error as exc:
        conn.rollback()
        raise StoreError(
            "設定の保存に失敗しました（変更も履歴も記録されていません）: "
            + str(exc))
    finally:
        conn.close()
    # 💡 WAL運用のDBでは複数DB間の原子性が保証されないため、
    # 💡 コミット後に履歴の存在を検証し、無ければ追記を再試行します。
    # 💡 それでも記録できなければ変更自体を元へ戻して失敗にします
    if not any(str(e.get("id")) == entry["id"]
               for e in read_history(cfg)):
        try:
            _append_history(cfg, entry)
        except StoreError:
            revert = _store_connect(cfg, item.db_file)
            try:
                revert.execute("BEGIN IMMEDIATE")
                _store_write_field(revert, cfg, item.field, current_field)
                revert.commit()
            finally:
                revert.close()
            raise StoreError(
                "履歴を記録できなかったため、変更を取り消しました")
    log_audit(cfg, actor_id, "undo" if undo_of else "change",
              item_key + ": " + current_display[:200]
              + " -> " + new_display[:200])
    if notify:
        notify_change(cfg, entry)
    return entry


def _display_from_field(item, field_value):
    # 💡 フィールド値から項目の表示文字列を作ります（item_currentの内部版）
    if item.kind == "text":
        return field_value if isinstance(field_value, str) \
            else str(field_value or "")
    if item.kind == "dictionary":
        return dictionary_to_text(field_value)
    if item.kind in ("int", "select"):
        try:
            return str(int(field_value))
        except (TypeError, ValueError):
            return str(item.default)
    if item.kind == "float":
        try:
            number = float(field_value)
        except (TypeError, ValueError):
            return str(item.default)
        return "-1" if number == -1 else ("%g" % number)
    if item.kind == "sticky":
        if isinstance(field_value, dict):
            entry = field_value.get(item.subkey)
            if isinstance(entry, dict):
                return str(entry.get("message", ""))
        raise StoreError("この固定文は見つかりません（削除された可能性）")
    if item.kind == "recruit":
        if isinstance(field_value, dict) and item.subkey in field_value:
            return item.subkey
        raise ConflictError("このジャンル名は既に変わっています")
    raise StoreError("未知の項目種別です")


def plan_undo(cfg, entry):
    # 💡 取り消し計画（項目キー・戻す値・期待する現在値）を返します
    item_key = str(entry.get("item", ""))
    before = str(entry.get("before", ""))
    after = str(entry.get("after", ""))
    if item_key.startswith("recruit:"):
        # 💡 現在のジャンル名（変更後の名前）から旧名へ戻します
        routes = store_read_field(cfg, "seito.store.db", "recruit_routes",
                                  default={}) or {}
        if not isinstance(routes, dict) or after not in routes:
            raise ConflictError(
                "現在のジャンル名が見つからないため取り消せません")
        return ("recruit:" + after, before, after)
    item = find_item(cfg, item_key)
    if item is None:
        raise ValueError("この項目はパネルから取り消せません: " + item_key)
    current = item_current(cfg, item)
    return (item_key, before, current)


def undo_entry(cfg, entry_id, actor_id, actor_name, notify=True):
    # 💡 履歴1件を取り消し、新しい変更として記録します
    target = None
    for entry in read_history(cfg):
        if str(entry.get("id")) == str(entry_id):
            target = entry
            break
    if target is None:
        raise ValueError("履歴が見つかりません")
    item_key, new_display, expected = plan_undo(cfg, target)
    return apply_change(cfg, item_key, new_display, expected,
                        actor_id, actor_name, undo_of=target["id"],
                        notify=notify)


# 📌 HTML描画（月夜・夜桜: 紺地＋桜色アクセント、外部リソースなし）
CSS = """
* { box-sizing: border-box; }
body { margin:0; font-family: "Hiragino Kaku Gothic ProN", "Yu Gothic",
  sans-serif; background:#0d1226; color:#e8e6f0; line-height:1.6; }
header { background:#141b38; border-bottom:2px solid #f2a7bb;
  padding:12px 16px; display:flex; flex-wrap:wrap; gap:8px 16px;
  align-items:center; justify-content:space-between; }
header .title { font-size:1.15rem; font-weight:bold; }
header .title span { color:#f2a7bb; }
nav { display:flex; gap:12px; align-items:center; flex-wrap:wrap; }
nav a { color:#f2a7bb; text-decoration:none; }
main { max-width:960px; margin:0 auto; padding:16px; }
.card { background:#171f42; border:1px solid #2a3468; border-radius:12px;
  padding:16px; margin:0 0 16px; }
.card h2 { margin:0 0 8px; font-size:1.1rem; color:#f7c3d0; }
.item { border-top:1px solid #2a3468; padding:14px 0; }
.item:first-of-type { border-top:none; }
.item h3 { margin:0 0 4px; font-size:1rem; }
.desc { color:#b9bce0; font-size:.9rem; margin:0 0 8px; }
.current { background:#0d1226; border:1px solid #2a3468; border-radius:8px;
  padding:8px 12px; white-space:pre-wrap; word-break:break-word;
  font-size:.95rem; }
.preview { background:#313338; color:#dbdee1; border-radius:8px;
  padding:10px 12px; margin-top:8px; white-space:pre-wrap;
  word-break:break-word; }
.preview .botname { color:#f2a7bb; font-weight:bold; font-size:.85rem; }
label { display:block; margin:10px 0 4px; font-size:.9rem; color:#b9bce0; }
textarea, input[type=text], input[type=number], select {
  width:100%; background:#0d1226; color:#e8e6f0; border:1px solid #2a3468;
  border-radius:8px; padding:10px; font-size:1rem; font-family:inherit; }
textarea { min-height:90px; }
button, .btn { display:inline-block; background:#c94f6d; color:#fff;
  border:none; border-radius:8px; padding:10px 20px; font-size:1rem;
  cursor:pointer; text-decoration:none; margin-top:10px; }
button.sub, .btn.sub { background:#2a3468; }
.banner { border-radius:8px; padding:12px 16px; margin:0 0 16px; }
.banner.ok { background:#1d3a2a; border:1px solid #3f7d57; }
.banner.err { background:#3d1a24; border:1px solid #c94f6d; }
.banner.info { background:#1a2447; border:1px solid #2a3468; }
.diff { display:grid; grid-template-columns:1fr 1fr; gap:12px; }
.diff h4 { margin:0 0 4px; color:#f7c3d0; }
table { width:100%; border-collapse:collapse; font-size:.92rem; }
th, td { border-bottom:1px solid #2a3468; padding:8px 6px;
  text-align:left; vertical-align:top; word-break:break-word; }
.secret { font-family:monospace; font-size:1.05rem; letter-spacing:1px;
  background:#0d1226; padding:10px; border-radius:8px; word-break:break-all; }
.codes { font-family:monospace; columns:2; }
.muted { color:#b9bce0; font-size:.9rem; }
@media (max-width:640px) {
  .diff { grid-template-columns:1fr; }
  main { padding:10px; }
  table { font-size:.85rem; }
}
"""


def esc(value):
    # 🛡️ 全出力エスケープ（XSS対策）
    return html.escape("" if value is None else str(value), quote=True)


def layout(title, body, session=None):
    # 💡 共通レイアウトです。ログイン中はナビとログアウトを出します
    nav = ""
    if session:
        nav = (
            '<nav><a href="/">設定トップ</a><a href="/history">変更履歴</a>'
            '<span class="muted">%s（%s）</span>'
            '<form method="post" action="/logout" style="display:inline">'
            '<input type="hidden" name="csrf" value="%s">'
            '<button type="submit" class="sub" style="margin:0;'
            'padding:6px 14px">ログアウト</button></form></nav>'
            % (esc(session["username"]),
               esc(RANK_LABELS.get(session["rank"], "")),
               esc(session["csrf"])))
    return (
        "<!DOCTYPE html><html lang=\"ja\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width,"
        " initial-scale=1\"><title>%s｜夜凪運営パネル</title>"
        "<style>%s</style></head><body>"
        "<header><div class=\"title\">🌙 夜凪 <span>運営パネル</span></div>%s"
        "</header><main>%s</main></body></html>"
        % (esc(title), CSS, nav, body))


def banner(kind, text):
    return '<div class="banner %s">%s</div>' % (kind, esc(text))


def sample_preview(text):
    # 💡 {user}等をサンプルに置換してDiscord風プレビューを作ります
    samples = {"user": "@サンプルさん", "username": "サンプルさん",
               "server": "夜凪", "guild": "夜凪", "count": "123",
               "member_count": "123", "channel": "#雑談"}
    replaced = re.sub(
        r"\{(\w+)\}",
        lambda m: samples.get(m.group(1), m.group(0)), text or "")
    return ('<div class="preview"><span class="botname">Bot</span><br>%s'
            "</div>" % esc(replaced))


def csrf_field(session):
    return ('<input type="hidden" name="csrf" value="%s">'
            % esc(session["csrf"]))


def render_login(cfg, message=""):
    # 💡 未ログイン／OAuth未設定（準備中）の画面です
    body = ""
    if message:
        body += banner("err", message)
    if not cfg.oauth_ready():
        body += (
            '<div class="card"><h2>準備中（管理者の設定待ち）</h2>'
            "<p>ログインの準備がまだ終わっていません。"
            "管理者が設定を終えるまでお待ちください。</p>"
            '<p class="muted">未設定: %s</p></div>'
            % esc("、".join(cfg.missing_settings())))
    else:
        body += (
            '<div class="card"><h2>ログイン</h2>'
            "<p>夜凪の運営メンバー専用です。"
            "Discordアカウントでログインし、二段階認証（認証アプリ）で"
            "確認します。</p>"
            '<a class="btn" href="/login">Discordでログイン</a></div>')
    return layout("ログイン", body)


def render_message(title, heading, text, session=None, kind="info"):
    body = ('<div class="card"><h2>%s</h2><p>%s</p>'
            '<a class="btn sub" href="/">トップへ戻る</a></div>'
            % (esc(heading), esc(text)))
    return layout(title, body, session)


def render_item_form(cfg, item, session):
    # 💡 項目1件分（現在値＋プレビュー＋編集フォーム、夜衛は閲覧のみ）
    try:
        current = item_current(cfg, item)
        error = ""
    except (StoreError, ConflictError) as exc:
        current = ""
        error = str(exc)
    parts = ['<div class="item"><h3>%s</h3><p class="desc">%s</p>'
             % (esc(item.label), esc(item.desc))]
    if error:
        parts.append(banner("err", "取得に失敗しました: " + error))
        parts.append("</div>")
        return "".join(parts)
    parts.append('<div class="current">%s</div>'
                 % esc(format_display(item, current)))
    if item.kind in ("text", "sticky"):
        parts.append(sample_preview(current))
    if session["rank"] < 2:
        parts.append('<p class="muted">夜衛の方は閲覧のみです。'
                     "変更は夜司以上の方にお願いしてください。</p>")
    else:
        parts.append('<form method="post" action="/preview">'
                     + csrf_field(session)
                     + '<input type="hidden" name="item" value="%s">'
                     % esc(item.key))
        if item.kind in ("text", "sticky", "dictionary"):
            rows = 6 if item.kind == "dictionary" else 4
            parts.append(
                '<label>新しい内容</label>'
                '<textarea name="new_value" rows="%d">%s</textarea>'
                % (rows, esc(current)))
        elif item.kind == "select":
            options = ""
            for value, label in (("-1", "既定に従う"), ("0", "オフ"),
                                 ("1", "オン")):
                selected = " selected" if current == value else ""
                options += ('<option value="%s"%s>%s</option>'
                            % (value, selected, label))
            parts.append('<label>新しい内容</label>'
                         '<select name="new_value">%s</select>' % options)
        elif item.kind == "recruit":
            parts.append('<label>新しいジャンル名</label>'
                         '<input type="text" name="new_value" value="%s">'
                         % esc(current))
        else:
            step = "1" if item.kind == "int" else "0.1"
            parts.append('<label>新しい内容（-1で既定）</label>'
                         '<input type="number" name="new_value" step="%s"'
                         ' value="%s">' % (step, esc(current)))
        parts.append('<button type="submit">変更内容を確認する</button>'
                     "</form>")
    parts.append("</div>")
    return "".join(parts)


def render_top(cfg, session, message="", kind="ok"):
    # 💡 Bot別カード＋最近の変更一覧です
    body = ""
    if message:
        body += banner(kind, message)
    items = list_items(cfg)
    for bot in ("影縫", "言ノ葉", "紡言", "星燈"):
        bot_items = [i for i in items if i.bot == bot]
        if not bot_items:
            continue
        body += '<div class="card"><h2>%s の設定</h2>' % esc(bot)
        for item in bot_items:
            body += render_item_form(cfg, item, session)
        body += "</div>"
    recent = read_history(cfg)[:5]
    body += '<div class="card"><h2>最近の変更</h2>'
    if not recent:
        body += '<p class="muted">まだ変更履歴がありません。</p>'
    else:
        body += render_history_table(cfg, recent, session, with_undo=False)
        body += '<a class="btn sub" href="/history">履歴をすべて見る</a>'
    body += "</div>"
    return layout("設定トップ", body, session)


def _format_ts(ts):
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(int(ts)))
    except (TypeError, ValueError, OverflowError):
        return str(ts)


def render_history_table(cfg, entries, session, with_undo=True):
    # 💡 履歴一覧（誰が・いつ・何を・変更前→変更後、source表示）
    rows = ""
    for entry in entries:
        item = find_item(cfg, str(entry.get("item", "")))
        before = format_display(item, str(entry.get("before", "")))
        after = format_display(item, str(entry.get("after", "")))
        undo = ""
        if with_undo and session["rank"] >= 2:
            undo = ('<form method="post" action="/undo">%s'
                    '<input type="hidden" name="entry_id" value="%s">'
                    '<button type="submit" class="sub" style="margin:0;'
                    'padding:6px 12px">取り消す</button></form>'
                    % (csrf_field(session), esc(entry.get("id", ""))))
        label = str(entry.get("label") or entry.get("item", ""))
        if entry.get("undo_of"):
            label += "（取り消し）"
        rows += ("<tr><td>%s</td><td>%s</td><td>%s<br>"
                 '<span class="muted">%s</span></td>'
                 "<td>%s → %s</td><td>%s</td></tr>"
                 % (esc(_format_ts(entry.get("ts"))),
                    esc(entry.get("actor_name", "")),
                    esc(label), esc(entry.get("source", "")),
                    esc(before[:200]), esc(after[:200]), undo))
    return ("<table><tr><th>日時</th><th>変更した人</th><th>項目</th>"
            "<th>変更前 → 変更後</th><th></th></tr>%s</table>" % rows)


def render_history(cfg, session):
    entries = read_history(cfg)
    body = '<div class="card"><h2>変更履歴</h2>'
    if session["rank"] < 2:
        body += ('<p class="muted">夜衛の方は閲覧のみです。'
                 "取り消しは夜司以上の方にお願いしてください。</p>")
    if not entries:
        body += '<p class="muted">まだ変更履歴がありません。</p>'
    else:
        body += render_history_table(cfg, entries, session, with_undo=True)
    body += "</div>"
    return layout("変更履歴", body, session)


def render_diff(cfg, session, item, current, new_display, undo_of=""):
    # 💡 差分確認画面（変更前／変更後）です。確定で初めて保存されます
    body = ('<div class="card"><h2>変更内容の確認</h2>'
            '<p>%s「%s」を次のように変更します。よければ「この内容で保存する」'
            "を押してください。</p>"
            '<div class="diff"><div><h4>変更前</h4>'
            '<div class="current">%s</div></div>'
            "<div><h4>変更後</h4>"
            '<div class="current">%s</div></div></div>'
            % (esc(item.bot), esc(item.label),
               esc(format_display(item, current)),
               esc(format_display(item, new_display))))
    if item.kind in ("text", "sticky"):
        body += "<h4>変更後の見た目（サンプル）</h4>" \
            + sample_preview(new_display)
    body += ('<form method="post" action="/confirm">%s'
             '<input type="hidden" name="item" value="%s">'
             '<input type="hidden" name="new_value" value="%s">'
             '<input type="hidden" name="expected" value="%s">'
             '<input type="hidden" name="undo_of" value="%s">'
             '<button type="submit">この内容で保存する</button> '
             '<a class="btn sub" href="/">やめる</a></form></div>'
             % (csrf_field(session), esc(item.key), esc(new_display),
                esc(current), esc(undo_of)))
    return layout("変更内容の確認", body, session)


def render_reauth(session, action, form, message=""):
    # 💡 変更操作の再認証（TOTP再入力）画面です。元の入力は保持します
    hidden = ""
    for name, values in form.items():
        if name in ("csrf", "reauth_code"):
            continue
        for value in values:
            hidden += ('<input type="hidden" name="%s" value="%s">'
                       % (esc(name), esc(value)))
    body = ""
    if message:
        body += banner("err", message)
    body += ('<div class="card"><h2>再認証が必要です</h2>'
             "<p>安全のため、変更の前に認証アプリの6桁コードを"
             "もう一度入力してください。</p>"
             '<form method="post" action="%s">%s%s'
             "<label>認証コード（6桁）</label>"
             '<input type="text" name="reauth_code" inputmode="numeric"'
             ' autocomplete="one-time-code">'
             '<button type="submit">確認して続ける</button></form></div>'
             % (esc(action), csrf_field(session), hidden))
    return layout("再認証", body, session)


# 📌 ユーザー（TOTP登録状態）の取得・更新
def get_user(cfg, user_id):
    conn = panel_db(cfg)
    try:
        row = conn.execute(
            "SELECT * FROM panel_users WHERE user_id = ?",
            (str(user_id),)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def upsert_user(cfg, user_id, username):
    conn = panel_db(cfg)
    try:
        conn.execute(
            "INSERT INTO panel_users (user_id, username, created_at) "
            "VALUES (?, ?, ?) ON CONFLICT(user_id) DO UPDATE SET "
            "username = excluded.username",
            (str(user_id), username, int(time.time())))
        conn.commit()
    finally:
        conn.close()


def check_totp_or_recovery(cfg, user_id, code):
    # 🔐 TOTPコード、または未使用リカバリーコード（1回限り）を検証します
    user = get_user(cfg, user_id)
    if not user or not user["totp_enabled"] or not user["totp_enc"]:
        return False
    try:
        secret = decrypt_secret(cfg, user["totp_enc"])
    except ValueError:
        return False
    if verify_totp(secret, code):
        return True
    code_hash = recovery_code_hash(user_id, code)
    conn = panel_db(cfg)
    try:
        cur = conn.execute(
            "UPDATE panel_recovery_codes SET used = 1 "
            "WHERE user_id = ? AND code_hash = ? AND used = 0",
            (str(user_id), code_hash))
        conn.commit()
        return cur.rowcount == 1
    finally:
        conn.close()


def client_ip_from_headers(forwarded_for, peer_ip):
    # 🛡️ X-Forwarded-Forの先頭は送信者が偽装できるため採用しません
    # 💡 Tailscale Funnel/Serve（tailscaled）が末尾へ付けた実IPを使い、
    # 💡 妥当なIPでなければ接続元IPへ倒します
    entries = [part.strip() for part in (forwarded_for or "").split(",")]
    for entry in reversed(entries):
        if not entry:
            continue
        try:
            return str(ipaddress.ip_address(entry))
        except ValueError:
            return peer_ip
    return peer_ip


# 📌 HTTPハンドラ
class PanelHandler(BaseHTTPRequestHandler):
    server_version = "YanagiOpsPanel/1.0"

    # 💡 アクセスログは出しますが、トークン等の値は含めません
    def log_message(self, fmt, *args):
        print("%s %s" % (self.address_string(), fmt % args), flush=True)

    @property
    def cfg(self):
        return self.server.cfg

    def client_ip(self):
        return client_ip_from_headers(
            self.headers.get("X-Forwarded-For", ""),
            self.client_address[0])

    def send_html(self, body, status=200, extra_headers=None):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def redirect(self, location, extra_headers=None):
        self.send_response(303)
        self.send_header("Location", location)
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def session_cookie_header(self, token):
        # 🔐 HttpOnly・SameSite=Lax。Secureはlocalhost開発時だけ外します
        secure = "" if self.cfg.base_url.startswith(
            ("http://localhost", "http://127.0.0.1")) else "; Secure"
        return ("panel_session=%s; Path=/; HttpOnly; SameSite=Lax%s"
                % (token, secure))

    def current_session(self):
        raw = self.headers.get("Cookie", "")
        jar = cookies.SimpleCookie()
        try:
            jar.load(raw)
        except cookies.CookieError:
            return None
        morsel = jar.get("panel_session")
        if morsel is None:
            return None
        return get_session(self.cfg, morsel.value)

    def refresh_session_rank(self, session):
        # 💡 一定間隔で役職を再確認し、剥奪・降格をセッションへ反映します
        # 💡 運営でなくなればセッションを切り、確認失敗が猶予を超えても切ります
        cfg = self.cfg
        now = int(time.time())
        checked_at = int(session.get("rank_checked_at") or 0)
        if now - checked_at <= RANK_RECHECK_SECONDS:
            return session
        try:
            rank = fetch_member_rank(cfg, session["user_id"])
        except StoreError as exc:
            if now - checked_at > RANK_RECHECK_GRACE_SECONDS:
                destroy_session_by_hash(cfg, session["token_hash"])
                log_audit(cfg, session["user_id"], "session_revoked",
                          "役職再確認失敗: " + str(exc))
                return None
            return session
        if rank < 1:
            destroy_session_by_hash(cfg, session["token_hash"])
            log_audit(cfg, session["user_id"], "session_revoked",
                      "運営ロールなし")
            return None
        if rank != session["rank"]:
            log_audit(cfg, session["user_id"], "rank_changed",
                      "%d -> %d" % (session["rank"], rank))
        update_session_rank(cfg, session, rank)
        return session

    def require_session(self, allow_totp_pending=False):
        # 💡 未ログインはログイン画面、TOTP未確認はTOTP画面へ送ります
        session = self.current_session()
        if session is not None:
            session = self.refresh_session_rank(session)
        if session is None:
            self.send_html(render_login(self.cfg))
            return None
        if not allow_totp_pending and not session["totp_verified_at"]:
            self.redirect("/totp")
            return None
        return session

    def read_form(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > 1024 * 1024:
            return {}
        raw = self.rfile.read(length).decode("utf-8", "replace")
        return urllib.parse.parse_qs(raw, keep_blank_values=True)

    def check_csrf(self, session, form):
        token = (form.get("csrf") or [""])[0]
        return hmac.compare_digest(token, session["csrf"])

    # 📌 GETルーティング
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)
        cfg = self.cfg
        if path == "/healthz":
            data = b'{"ok": true}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path == "/login":
            self.handle_login_start()
            return
        if path == "/auth/callback":
            self.handle_callback(query)
            return
        if path == "/totp":
            session = self.require_session(allow_totp_pending=True)
            if session:
                self.render_totp_page(session)
            return
        if path == "/":
            session = self.require_session()
            if session:
                message = ""
                if (query.get("done") or [""])[0] == "1":
                    message = "反映しました。Botの再起動は不要です。"
                self.send_html(render_top(cfg, session, message))
            return
        if path == "/history":
            session = self.require_session()
            if session:
                self.send_html(render_history(cfg, session))
            return
        self.send_html(render_message(
            "見つかりません", "ページが見つかりません",
            "URLを確認してください。"), status=404)

    # 📌 POSTルーティング
    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        form = self.read_form()
        if path == "/logout":
            session = self.require_session(allow_totp_pending=True)
            if session and self.check_csrf(session, form):
                raw = self.headers.get("Cookie", "")
                jar = cookies.SimpleCookie()
                jar.load(raw)
                morsel = jar.get("panel_session")
                destroy_session(self.cfg, morsel.value if morsel else "")
                log_audit(self.cfg, session["user_id"], "logout")
            self.redirect("/", {"Set-Cookie":
                                "panel_session=; Path=/; Max-Age=0; HttpOnly;"
                                " SameSite=Lax"})
            return
        session = self.require_session(allow_totp_pending=True)
        if session is None:
            return
        if not self.check_csrf(session, form):
            self.send_html(render_message(
                "エラー", "送信内容を確認できませんでした",
                "画面を再読み込みして、もう一度お試しください。", session),
                status=400)
            return
        if path == "/totp/setup":
            self.handle_totp_setup(session, form)
        elif path == "/totp/verify":
            self.handle_totp_verify(session, form)
        elif path in ("/preview", "/confirm", "/undo"):
            if not session["totp_verified_at"]:
                self.redirect("/totp")
                return
            if session["rank"] < 2:
                self.send_html(render_message(
                    "権限不足", "変更できません",
                    "夜衛の方は閲覧のみです。変更は夜司以上の方に"
                    "お願いしてください。", session), status=403)
                return
            if path == "/preview":
                self.handle_preview(session, form)
            elif path == "/confirm":
                self.handle_confirm(session, form)
            else:
                self.handle_undo(session, form)
        else:
            self.send_html(render_message(
                "見つかりません", "ページが見つかりません",
                "URLを確認してください。", session), status=404)

    # 📌 Discord OAuth2ログイン（PKCE S256＋state）
    def handle_login_start(self):
        cfg = self.cfg
        if not cfg.oauth_ready():
            self.send_html(render_login(cfg))
            return
        locked = rate_limit_locked(cfg, "login:" + self.client_ip())
        if locked:
            self.send_html(render_login(
                cfg, "試行回数が多いため一時的にロックしています。"
                     "約%d分後にもう一度お試しください。"
                     % max(1, locked // 60)), status=429)
            return
        state = secrets.token_urlsafe(24)
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(
            hashlib.sha256(verifier.encode("ascii")).digest()
        ).decode("ascii").rstrip("=")
        conn = panel_db(cfg)
        try:
            conn.execute(
                "DELETE FROM panel_oauth_states WHERE created_at < ?",
                (int(time.time()) - 600,))
            conn.execute(
                "INSERT INTO panel_oauth_states (state, verifier, created_at)"
                " VALUES (?, ?, ?)", (state, verifier, int(time.time())))
            conn.commit()
        finally:
            conn.close()
        params = urllib.parse.urlencode({
            "client_id": cfg.client_id,
            "redirect_uri": cfg.base_url + "/auth/callback",
            "response_type": "code",
            "scope": "identify",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        })
        self.redirect("https://discord.com/api/oauth2/authorize?" + params)

    def handle_callback(self, query):
        cfg = self.cfg
        ip_key = "login:" + self.client_ip()
        code = (query.get("code") or [""])[0]
        state = (query.get("state") or [""])[0]
        if not cfg.oauth_ready() or not code or not state:
            self.send_html(render_login(cfg, "ログインに失敗しました。"),
                           status=400)
            return
        conn = panel_db(cfg)
        try:
            row = conn.execute(
                "SELECT verifier FROM panel_oauth_states WHERE state = ?",
                (state,)).fetchone()
            conn.execute(
                "DELETE FROM panel_oauth_states WHERE state = ?", (state,))
            conn.commit()
        finally:
            conn.close()
        if row is None:
            rate_limit_failure(cfg, ip_key)
            log_audit(cfg, "", "login_failure", "state不一致")
            self.send_html(render_login(
                cfg, "ログインの確認に失敗しました。もう一度お試しください。"),
                status=400)
            return
        try:
            token_data = discord_request(cfg, "POST", "/oauth2/token", "",
                                         form={
                                             "client_id": cfg.client_id,
                                             "client_secret":
                                                 cfg.client_secret,
                                             "grant_type":
                                                 "authorization_code",
                                             "code": code,
                                             "redirect_uri":
                                                 cfg.base_url
                                                 + "/auth/callback",
                                             "code_verifier": row["verifier"],
                                         })
            access_token = token_data.get("access_token", "")
            me = discord_request(cfg, "GET", "/users/@me", access_token,
                                 bot=False)
            user_id = str(me.get("id", ""))
            username = str(me.get("global_name") or me.get("username")
                           or user_id)
            rank = fetch_member_rank(cfg, user_id)
        except StoreError as exc:
            rate_limit_failure(cfg, ip_key)
            log_audit(cfg, "", "login_failure", str(exc))
            self.send_html(render_login(
                cfg, "Discordとの通信に失敗しました。時間をおいて"
                     "もう一度お試しください。"), status=502)
            return
        if rank < 1:
            rate_limit_failure(cfg, ip_key)
            log_audit(cfg, user_id, "login_failure", "運営ロールなし")
            self.send_html(render_message(
                "権限がありません", "運営メンバー専用です",
                "このパネルは夜凪の運営メンバーだけが使えます。"
                "心当たりがない場合は管理者へ連絡してください。"),
                status=403)
            return
        rate_limit_reset(cfg, ip_key)
        upsert_user(cfg, user_id, username)
        token = create_session(cfg, user_id, username, rank)
        log_audit(cfg, user_id, "login_success", "rank=%d" % rank)
        self.redirect("/totp",
                      {"Set-Cookie": self.session_cookie_header(token)})

    # 📌 TOTP登録・確認
    def render_totp_page(self, session, message=""):
        cfg = self.cfg
        user = get_user(cfg, session["user_id"])
        body = banner("err", message) if message else ""
        if user and user["totp_enabled"]:
            body += (
                '<div class="card"><h2>二段階認証の確認</h2>'
                "<p>認証アプリに表示されている6桁コードを入力してください。"
                "アプリが使えないときはリカバリーコードも使えます。</p>"
                '<form method="post" action="/totp/verify">%s'
                "<label>認証コード</label>"
                '<input type="text" name="code" inputmode="numeric"'
                ' autocomplete="one-time-code">'
                '<button type="submit">確認する</button></form></div>'
                % csrf_field(session))
        else:
            # 💡 初回登録: 保留中シークレットがあれば再利用します
            secret = ""
            if user and user["totp_enc"]:
                try:
                    secret = decrypt_secret(cfg, user["totp_enc"])
                except ValueError:
                    secret = ""
            if not secret:
                secret = new_totp_secret()
                conn = panel_db(cfg)
                try:
                    conn.execute(
                        "UPDATE panel_users SET totp_enc = ?,"
                        " totp_enabled = 0 WHERE user_id = ?",
                        (encrypt_secret(cfg, secret), session["user_id"]))
                    conn.commit()
                finally:
                    conn.close()
            grouped = " ".join(
                secret[i:i + 4] for i in range(0, len(secret), 4))
            body += (
                '<div class="card"><h2>二段階認証の登録</h2>'
                "<p>初めてのログインです。Google Authenticatorなどの"
                "認証アプリに、次のシークレットを手入力で登録してください。"
                "（QRコード読み取り用URIも下にあります）</p>"
                "<label>手入力用シークレット</label>"
                '<div class="secret">%s</div>'
                "<label>otpauth URI（QRコード化用）</label>"
                '<div class="secret">%s</div>'
                '<form method="post" action="/totp/setup">%s'
                "<label>アプリに表示された6桁コード</label>"
                '<input type="text" name="code" inputmode="numeric"'
                ' autocomplete="one-time-code">'
                '<button type="submit">登録を完了する</button></form></div>'
                % (esc(grouped),
                   esc(otpauth_uri(secret, session["username"])),
                   csrf_field(session)))
        self.send_html(layout("二段階認証", body, session))

    def _totp_rate_key(self, session):
        # 🛡️ IPを含めると偽装・回線変更で回避できるためユーザー単位にします
        return "totp-user:%s" % session["user_id"]

    def handle_totp_setup(self, session, form):
        cfg = self.cfg
        key = self._totp_rate_key(session)
        locked = rate_limit_locked(cfg, key)
        if locked:
            self.render_totp_page(
                session, "試行回数が多いため一時的にロックしています。"
                         "約%d分後にもう一度お試しください。"
                         % max(1, locked // 60))
            return
        user = get_user(cfg, session["user_id"])
        secret = ""
        if user and user["totp_enc"] and not user["totp_enabled"]:
            try:
                secret = decrypt_secret(cfg, user["totp_enc"])
            except ValueError:
                secret = ""
        code = (form.get("code") or [""])[0]
        if not secret or not verify_totp(secret, code):
            rate_limit_failure(cfg, key)
            log_audit(cfg, session["user_id"], "totp_failure", "登録時")
            self.render_totp_page(
                session, "コードが合いません。アプリの表示を確認して"
                         "もう一度入力してください。")
            return
        rate_limit_reset(cfg, key)
        codes = new_recovery_codes(10)
        conn = panel_db(cfg)
        try:
            conn.execute(
                "UPDATE panel_users SET totp_enabled = 1 WHERE user_id = ?",
                (session["user_id"],))
            conn.execute(
                "DELETE FROM panel_recovery_codes WHERE user_id = ?",
                (session["user_id"],))
            for recovery in codes:
                conn.execute(
                    "INSERT INTO panel_recovery_codes (user_id, code_hash)"
                    " VALUES (?, ?)",
                    (session["user_id"],
                     recovery_code_hash(session["user_id"], recovery)))
            conn.commit()
        finally:
            conn.close()
        update_session_verified(cfg, session)
        log_audit(cfg, session["user_id"], "totp_setup")
        items = "".join("<li>%s</li>" % esc(c) for c in codes)
        body = ('<div class="card"><h2>登録が完了しました</h2>'
                "<p>リカバリーコードです。認証アプリが使えなくなったときに"
                "1回だけ使えます。<strong>この画面でしか表示されません。</strong>"
                "安全な場所に保存してください。</p>"
                '<ul class="codes">%s</ul>'
                '<a class="btn" href="/">設定トップへ</a></div>' % items)
        self.send_html(layout("登録完了", body, session))

    def handle_totp_verify(self, session, form):
        cfg = self.cfg
        key = self._totp_rate_key(session)
        locked = rate_limit_locked(cfg, key)
        if locked:
            self.render_totp_page(
                session, "試行回数が多いため一時的にロックしています。"
                         "約%d分後にもう一度お試しください。"
                         % max(1, locked // 60))
            return
        code = (form.get("code") or [""])[0]
        if not check_totp_or_recovery(cfg, session["user_id"], code):
            rate_limit_failure(cfg, key)
            log_audit(cfg, session["user_id"], "totp_failure", "ログイン時")
            self.render_totp_page(
                session, "コードが合いません。もう一度入力してください。")
            return
        rate_limit_reset(cfg, key)
        update_session_verified(cfg, session)
        log_audit(cfg, session["user_id"], "totp_success")
        self.redirect("/")

    # 📌 変更操作の再認証ゲート（ログイン確認から10分以内）
    def ensure_fresh(self, session, form, action):
        # 💡 新鮮ならTrue。再認証画面を出したらFalseを返します
        cfg = self.cfg
        if time.time() - session["totp_verified_at"] <= FRESH_AUTH_SECONDS:
            return True
        code = (form.get("reauth_code") or [""])[0]
        if code:
            key = self._totp_rate_key(session)
            if rate_limit_locked(cfg, key):
                self.send_html(render_reauth(
                    session, action, form,
                    "試行回数が多いため一時的にロックしています。"),
                    status=429)
                return False
            if check_totp_or_recovery(cfg, session["user_id"], code):
                rate_limit_reset(cfg, key)
                update_session_verified(cfg, session)
                log_audit(cfg, session["user_id"], "reauth_success")
                return True
            rate_limit_failure(cfg, key)
            log_audit(cfg, session["user_id"], "totp_failure", "再認証時")
            self.send_html(render_reauth(
                session, action, form,
                "コードが合いません。もう一度入力してください。"))
            return False
        self.send_html(render_reauth(session, action, form))
        return False

    # 📌 差分確認・保存・取り消し
    def handle_preview(self, session, form):
        cfg = self.cfg
        item_key = (form.get("item") or [""])[0]
        item = find_item(cfg, item_key)
        if item is None:
            self.send_html(render_message(
                "エラー", "項目が見つかりません",
                "画面を再読み込みしてください。", session), status=400)
            return
        try:
            new_display = validate_item_value(
                item, (form.get("new_value") or [""])[0])
            current = item_current(cfg, item)
        except ValueError as exc:
            self.send_html(render_top(cfg, session, str(exc), kind="err"))
            return
        except (StoreError, ConflictError) as exc:
            self.send_html(render_top(
                cfg, session, "取得に失敗しました: " + str(exc), kind="err"))
            return
        if item.kind == "recruit" and new_display != current:
            routes = store_read_field(cfg, item.db_file, item.field,
                                      default={}) or {}
            if isinstance(routes, dict) and new_display in routes:
                self.send_html(render_top(
                    cfg, session,
                    "ジャンル名「%s」は既にあります。" % new_display,
                    kind="err"))
                return
        self.send_html(render_diff(cfg, session, item, current, new_display))

    def handle_confirm(self, session, form):
        if not self.ensure_fresh(session, form, "/confirm"):
            return
        cfg = self.cfg
        item_key = (form.get("item") or [""])[0]
        new_display = (form.get("new_value") or [""])[0]
        expected = (form.get("expected") or [""])[0]
        undo_of = (form.get("undo_of") or [""])[0] or None
        try:
            apply_change(cfg, item_key, new_display, expected,
                         session["user_id"], session["username"],
                         undo_of=undo_of)
        except ConflictError as exc:
            log_audit(cfg, session["user_id"], "conflict", item_key)
            self.send_html(render_message(
                "競合", "他の人が先に変更しました",
                str(exc) + " トップ画面で現在の値を確認して、"
                "もう一度やり直してください。", session), status=409)
            return
        except ValueError as exc:
            self.send_html(render_top(cfg, session, str(exc), kind="err"))
            return
        except StoreError as exc:
            self.send_html(render_message(
                "保存失敗", "保存に失敗しました",
                str(exc) + " 管理者へ連絡してください。", session),
                status=502)
            return
        self.redirect("/?done=1")

    def handle_undo(self, session, form):
        cfg = self.cfg
        entry_id = (form.get("entry_id") or [""])[0]
        target = None
        for entry in read_history(cfg):
            if str(entry.get("id")) == entry_id:
                target = entry
                break
        if target is None:
            self.send_html(render_message(
                "エラー", "履歴が見つかりません",
                "画面を再読み込みしてください。", session), status=400)
            return
        try:
            item_key, new_display, expected = plan_undo(cfg, target)
        except (ValueError, StoreError, ConflictError) as exc:
            self.send_html(render_message(
                "取り消し不可", "この変更は取り消せません",
                str(exc), session), status=409)
            return
        item = find_item(cfg, item_key)
        self.send_html(render_diff(cfg, session, item, expected, new_display,
                                   undo_of=target["id"]))


def main():
    cfg = Config.from_env()
    panel_db(cfg).close()
    backup_panel_db(cfg)
    server = ThreadingHTTPServer(("0.0.0.0", cfg.port), PanelHandler)
    server.cfg = cfg
    print("yanagi ops panel listening on port %d" % cfg.port, flush=True)
    if not cfg.oauth_ready():
        print("OAuth未設定のため準備中表示になります: "
              + ", ".join(cfg.missing_settings()), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
