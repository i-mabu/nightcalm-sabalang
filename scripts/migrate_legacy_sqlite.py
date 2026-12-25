# 📌 旧nightcalm SQLiteからSabaLang store取り込み用JSONを生成する
# 💡 読み取り専用で開き、秘密情報は扱わない。出力はbot別のimport-store用JSON、
# 💡 共有履歴へ入れるポイント台帳JSON、件数と未移行項目の報告JSONである

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# 📌 旧ログキーからSabaLang側のログ種別への対応
LOG_EVENTS = {
    "autorole_refused": "autorole_refused",
    "invite_create": "invite_create",
    "invite_join": "invite_join",
    "invite_leave": "invite_leave",
    "member_join": "member_join",
    "member_leave": "member_leave",
    "message_delete": "message_delete",
    "message_edit": "message_edit",
    "role_update": "role_update",
    "voice.join": "voice_join",
    "voice.leave": "voice_leave",
}
CATEGORY_LOG_RE = re.compile(r"^log\.voice\.category\.(\d+)\.(join|leave)$")
SNOWFLAKE_RE = re.compile(r"^\d{17,20}$")


# 💡 import-storeが読む1レコードを作る
def record(scope: str, scope_id: str, field: str, value: Any) -> dict[str, Any]:
    return {"scope": scope, "scope_id": scope_id, "field": field, "value": value}


# 💡 JSON文字列を読み、壊れていれば移行を止める
def parse_json(raw: str, label: str) -> Any:
    try:
        return json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValueError(f"{label}のJSONが壊れています") from error


# 💡 ISO時刻をepoch秒へ変える（空や不正値は0）
def epoch_seconds(raw: str) -> int:
    if not raw:
        return 0
    text = raw.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    # 💡 Pythonのfromisoformatが読める小数桁へそろえる
    text = re.sub(r"(\.\d{6})\d+(?=[+-]\d\d:\d\d$)", r"\1", text)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return 0
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return int(parsed.timestamp())


# 💡 表が存在するか確かめる
def table_exists(connection: sqlite3.Connection, table: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table,),
    ).fetchone()
    return row is not None


# 💡 表の件数を数える（無い表は0）
def table_count(connection: sqlite3.Connection, table: str) -> int:
    if not table_exists(connection, table):
        return 0
    return int(connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])


# 📌 移行本体
def build_migration(
    connection: sqlite3.Connection, guild_id: str, yaji_role_id: str
) -> tuple[dict[str, list[dict[str, Any]]], list[dict[str, Any]], dict[str, Any]]:
    if not SNOWFLAKE_RE.match(guild_id):
        raise ValueError("guild_idの形式が不正です")
    if yaji_role_id and not SNOWFLAKE_RE.match(yaji_role_id):
        raise ValueError("yaji_role_idの形式が不正です")

    imports: dict[str, list[dict[str, Any]]] = {
        "seito": [],
        "kagenui": [],
        "tsuyu": [],
        "kotonoha": [],
        "tsumugikoto": [],
    }
    report: dict[str, Any] = {
        "guild_id": guild_id,
        "settings_total": 0,
        "settings_migrated": 0,
        "settings_unmigrated": [],
        "log_destinations": 0,
        "category_log_destinations": 0,
        "blacklist_members": 0,
        "point_accounts": 0,
        "point_ledger_records": 0,
        "site_cursors": {},
        "excluded_other_guild": {},
        "empty_or_operational_tables": {},
    }

    # ⚙️ サーバー機能設定
    settings: dict[str, Any] = {}
    if table_exists(connection, "guild_feature_settings"):
        rows = connection.execute(
            """
            SELECT setting_key, setting_json
            FROM guild_feature_settings
            WHERE guild_id = ?
            ORDER BY setting_key
            """,
            (guild_id,),
        ).fetchall()
        report["settings_total"] = len(rows)
        for key, raw in rows:
            settings[key] = parse_json(raw, f"guild_feature_settings.{key}")

    log_channels: dict[str, str] = {}
    staff_roles: dict[str, str] = {}
    migrated_keys: set[str] = set()

    def migrate_setting(key: str) -> Any:
        migrated_keys.add(key)
        return settings.get(key)

    autorole = migrate_setting("autorole")
    if isinstance(autorole, dict):
        if autorole.get("user_role_id"):
            imports["kagenui"].append(
                record(
                    "guild",
                    guild_id,
                    "autorole_user_role_id",
                    str(autorole["user_role_id"]),
                )
            )
        if autorole.get("bot_role_id"):
            imports["kagenui"].append(
                record(
                    "guild",
                    guild_id,
                    "autorole_bot_role_id",
                    str(autorole["bot_role_id"]),
                )
            )

    for old_key, channel_field, message_field in (
        ("member_join", "welcome_channel_id", "welcome_message"),
        ("member_leave", "goodbye_channel_id", "goodbye_message"),
    ):
        value = migrate_setting(old_key)
        if isinstance(value, dict):
            if value.get("channel_id"):
                imports["kagenui"].append(
                    record("guild", guild_id, channel_field, str(value["channel_id"]))
                )
            if value.get("message") is not None:
                imports["kagenui"].append(
                    record("guild", guild_id, message_field, str(value["message"]))
                )

    for key, value in settings.items():
        if not key.startswith("log."):
            continue
        destination = str(value or "")
        if not destination:
            migrated_keys.add(key)
            continue
        category_match = CATEGORY_LOG_RE.match(key)
        if category_match:
            category_id, kind = category_match.groups()
            event = f"voice_category_{kind}"
            log_channels[f"{event}:{category_id}"] = destination
            report["category_log_destinations"] += 1
            migrated_keys.add(key)
            continue
        old_event = key.removeprefix("log.")
        event = LOG_EVENTS.get(old_event)
        if event is None:
            continue
        log_channels[event] = destination
        migrated_keys.add(key)

    if log_channels:
        imports["kagenui"].append(
            record("guild", guild_id, "log_channels", log_channels)
        )
        report["log_destinations"] = len(log_channels)

    ticket = migrate_setting("ticket.config")
    if isinstance(ticket, dict):
        if ticket.get("category_id"):
            imports["seito"].append(
                record("guild", guild_id, "ticket_category", str(ticket["category_id"]))
            )
        if ticket.get("staff_role_id"):
            imports["seito"].append(
                record(
                    "guild", guild_id, "ticket_staff_role", str(ticket["staff_role_id"])
                )
            )

    tsukigakure = migrate_setting("tsukigakure.config")
    if isinstance(tsukigakure, dict):
        if tsukigakure.get("category_id"):
            imports["seito"].append(
                record("guild", guild_id, "tsuki_category", str(tsukigakure["category_id"]))
            )
        if tsukigakure.get("staff_role_id"):
            imports["seito"].append(
                record(
                    "guild", guild_id, "tsuki_staff_role", str(tsukigakure["staff_role_id"])
                )
            )

    staff = migrate_setting("staff.roles")
    if isinstance(staff, dict):
        staff_roles = {str(key): str(value) for key, value in staff.items() if value}
    if yaji_role_id:
        staff_roles["yaji"] = yaji_role_id
    if staff_roles:
        # 💡 shared項目のため、星燈の取り込みで共有storeへ入る
        imports["seito"].append(record("guild", guild_id, "staff_roles", staff_roles))
    report["staff_roles"] = sorted(staff_roles)

    report["settings_migrated"] = len(migrated_keys & set(settings))
    report["settings_unmigrated"] = sorted(set(settings) - migrated_keys)

    # ⛔ ブラックリスト（共有メンバー項目）
    if table_exists(connection, "guild_user_blacklist"):
        rows = connection.execute(
            """
            SELECT user_id, reason
            FROM guild_user_blacklist
            WHERE guild_id = ?
            ORDER BY user_id
            """,
            (guild_id,),
        ).fetchall()
        for user_id, reason in rows:
            scope_id = f"{guild_id}:{user_id}"
            imports["seito"].append(record("member", scope_id, "blacklisted", True))
            imports["seito"].append(
                record("member", scope_id, "blacklist_reason", str(reason or ""))
            )
        report["blacklist_members"] = len(rows)
        report["excluded_other_guild"]["blacklist"] = int(
            connection.execute(
                "SELECT COUNT(*) FROM guild_user_blacklist WHERE guild_id <> ?",
                (guild_id,),
            ).fetchone()[0]
        )

    # 🎮 ポイント残高と日次・クールダウン状態
    if table_exists(connection, "point_accounts"):
        rows = connection.execute(
            """
            SELECT user_id, balance, earned_today, earned_date, last_earned_at
            FROM point_accounts
            WHERE guild_id = ?
            ORDER BY user_id
            """,
            (guild_id,),
        ).fetchall()
        for user_id, balance, earned_today, earned_date, last_earned_at in rows:
            scope_id = f"{guild_id}:{user_id}"
            imports["seito"].append(
                record("member", scope_id, "points", int(balance))
            )
            imports["kagenui"].append(
                record("member", scope_id, "daily_points", int(earned_today))
            )
            imports["kagenui"].append(
                record("member", scope_id, "daily_date", str(earned_date or ""))
            )
            imports["kagenui"].append(
                record(
                    "member",
                    scope_id,
                    "last_points_at",
                    epoch_seconds(str(last_earned_at or "")),
                )
            )
        report["point_accounts"] = len(rows)
        report["excluded_other_guild"]["point_accounts"] = int(
            connection.execute(
                "SELECT COUNT(*) FROM point_accounts WHERE guild_id <> ?",
                (guild_id,),
            ).fetchone()[0]
        )

    # 🎮 ポイント台帳は共有履歴game_logsへ入れる形で別出力する
    history: list[dict[str, Any]] = []
    if table_exists(connection, "point_ledger"):
        rows = connection.execute(
            """
            SELECT user_id, delta, reason, created_at
            FROM point_ledger
            WHERE guild_id = ?
            ORDER BY created_at, transaction_id
            """,
            (guild_id,),
        ).fetchall()
        for user_id, delta, reason, created_at in rows:
            history.append(
                {
                    "name": "game_logs",
                    "guild_id": guild_id,
                    "member_id": str(user_id),
                    "data": {
                        "game": "system",
                        "delta": int(delta),
                        "reason": str(reason or ""),
                    },
                    "created_at": str(created_at or ""),
                }
            )
        report["point_ledger_records"] = len(history)
        report["excluded_other_guild"]["point_ledger"] = int(
            connection.execute(
                "SELECT COUNT(*) FROM point_ledger WHERE guild_id <> ?",
                (guild_id,),
            ).fetchone()[0]
        )

    # 📨 サイト連携カーソル（再通知・二重チケット化を防ぐ）
    cursors: dict[str, int] = {}
    if table_exists(connection, "site_notify_cursors"):
        for kind, last_id in connection.execute(
            "SELECT kind, last_id FROM site_notify_cursors ORDER BY kind"
        ):
            cursors[str(kind)] = int(last_id)
    report["site_cursors"] = cursors
    if "contact_ticket" in cursors:
        imports["seito"].append(
            record("guild", guild_id, "site_contact_cursor", cursors["contact_ticket"])
        )
    if "application" in cursors:
        imports["tsuyu"].append(
            record("guild", guild_id, "application_cursor", cursors["application"])
        )
    if "contact" in cursors:
        imports["tsuyu"].append(
            record("guild", guild_id, "contact_cursor", cursors["contact"])
        )

    # 🗄️ 空の機能表と、移行対象外の運用表を報告へ残す
    for table in (
        "audio_engine_settings",
        "dictionaries",
        "dictionary_entries",
        "guild_settings",
        "invite_joins",
        "invite_links",
        "omikuji_draws",
        "read_aloud_settings",
        "recruitment_participants",
        "recruitments",
        "shop_items",
        "sticky_messages",
        "user_inventory",
        "user_settings",
        "bots",
        "discord_operations",
        "event_dead_letters",
        "event_idempotency_keys",
        "event_inbox",
        "gateway_sessions",
        "worker_instances",
    ):
        report["empty_or_operational_tables"][table] = table_count(connection, table)

    report["import_records"] = {bot: len(rows) for bot, rows in imports.items()}
    return imports, history, report


# 📌 CLI
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="旧nightcalm SQLiteからSabaLang取り込み用JSONを生成します"
    )
    parser.add_argument("--db", required=True, help="旧SQLiteのコピー")
    parser.add_argument("--guild-id", required=True, help="移行先ギルドID")
    parser.add_argument("--yaji-role-id", default="", help="夜司ロールID")
    parser.add_argument("--out-dir", required=True, help="出力先フォルダ")
    args = parser.parse_args(argv)

    db_path = Path(args.db)
    if not db_path.is_file():
        print(f"DBが見つかりません: {db_path}", file=sys.stderr)
        return 2
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            print(f"integrity_check失敗: {integrity}", file=sys.stderr)
            return 1
        imports, history, report = build_migration(
            connection, args.guild_id, args.yaji_role_id
        )
    finally:
        connection.close()

    for bot, rows in imports.items():
        (out_dir / f"{bot}.json").write_text(
            json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    (out_dir / "game-logs-history.json").write_text(
        json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (out_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
