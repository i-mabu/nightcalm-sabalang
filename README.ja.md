# 🌙 SabaLang版「nightcalm」

[English](README.md) | [日本語](README.ja.md)

SabaLang v0.39.4 で書いた nightcalm（星燈・影縫・月結・言ノ葉・紡言の5体）です。夜凪ギルドのみ許可で本番稼働しています。固定する本体版は `sabalang-version.txt` と `requirements.lock.txt` が正本です。

秘密情報や実ギルドIDはコードへ書かず、環境変数名だけを使っています（値は書きません）。許可サーバーは環境変数で渡し、許可外・ブラックリスト対象のサーバーからはBot自身が退出します。

## 使い方

実行には [SabaLang本体](https://github.com/sabalang/sabalang) が必要です。本体をインストールしたうえで、このリポジトリのフォルダで次を実行してください。

```bash
saba check <ファイル>.saba   # 検査だけ（接続しません）
saba test .                  # 偽Discordでテスト（接続しません）
```

実接続する場合は、本体のREADMEに従って環境変数でトークン等を設定してください（値はコードへ書かないでください）。

## ファイル

| ファイル | Bot | 内容 |
|---|---|---|
| `seito.saba` | 星燈（general） | 汎用Bot。10コマンド＋schedule |
| `kagenui.saba` | 影縫（backstage） | 管理・裏方Bot。6コマンド＋イベント自動化 |
| `tsuyu.saba` | 月結（tsuyu） | サイト連携通知Bot。通知先設定コマンド1件（サブコマンド3件）＋schedule 3件 |
| `kotonoha.saba` | 言ノ葉（read_aloud_a） | 読み上げBot（A）。7コマンド |
| `tsumugikoto.saba` | 紡言（read_aloud_b） | 読み上げBot（B）。言ノ葉と同一機能で、差分はbot名・表示名のみ |
| `parts/seito/*.saba` | 星燈 | `seito.saba` から import する機能別ファイル（common / member_role / omikuji / ticket / tsukigakure / ai_invite / recruit / staff_owner / schedules / newyear） |
| `parts/kagenui/*.saba` | 影縫 | `kagenui.saba` から import する機能別ファイル（common / log_format / log_mask / sticky / events / temp_vc / commands / schedules / ops） |
| `parts/kotonoha/*.saba`、`parts/tsumugikoto/*.saba` | 言ノ葉・紡言 | 各入口ファイルから import する機能別ファイル（common / events / voice_commands / config / dictionary_speakers / transcribe / schedules） |
| `*.test.json` | 各Bot | `saba test` 用の期待文字列 |
| `MISSING_FEATURES.md` | — | 解消済み・残件・対象外と理由 |

星燈・影縫・言ノ葉・紡言は入口ファイルに bot 宣言・store・import だけを置き、残りは `parts/` 配下の `extension` ファイルへ機能ごとに分けています。宣言順は分割前と同じで、import 先は入口経由で検査され、単体ではテスト対象になりません。言ノ葉・紡言は同じ構成ですが、フッターや履歴キーの文字列へBot名が埋め込まれているため、共通部分の切り出しには名前のパラメータ化が必要で、現状は複製のままです。月結（404行・単一目的）は分割せず1ファイルのままです。

## v0.20.1〜v0.21.0への追随（実接続監査修正・額縁生成）

- **intent名対応表（v0.20.4）**: 本体側でDiscord API名からdiscord.py属性名への対応が入り、`guild_members`・`guild_invites`・`guild_voice_states`・`message_content`等が実接続でも有効になりました。試作側の宣言名はもともと正しく、変更は不要でした。あわせて星燈は `/ticket close` の会話要約で `fetch_messages` の本文を読むため、不足していた特権intent `message_content` を追加しました（実接続時は開発者ポータル側でも有効化が必要です）。影縫・言ノ葉・紡言は宣言済み、月結は `guilds` だけで足ります。
- **自動defer（v0.20.2・v0.20.4）**: 処理が2秒を超えると本体が自動でdeferし、応答期限切れ時はチャンネル送信（ephemeralはDM）へ倒します。星燈 `/ranking` 等は明示deferなしでこの経路に任せます。`/ai` は自動deferが非ephemeralの「考え中」のため、質問と回答を本人だけに見せる明示の `defer ephemeral` を残しています（自動defer後に明示deferが来ても成功扱いになる競合修正済みです）。
- **例外の日本語化・捕捉可能化（v0.20.3・v0.20.4）**: Botフォルダへの書き込み失敗、ファイル読み込み、録音フォルダ作成、store破損が日本語の捕捉できるエラーになりました。言ノ葉・紡言の `/transcribe start`・`stop` をtry/catchで包み、失敗時は開始要求の状態を戻して理由（`error.message`）を案内します。星燈 `/ai`・言ノ葉／紡言の文字起こし失敗案内にも理由を添えます。
- **部品容量・ID重複の検査（v0.20.4）**: 部品の行数容量とbutton/select間のID重複が検査で弾かれるようになりました。星燈のゲームパネル（13ボタン）・数字当て（9ボタン）・ロールパネル（5ボタン）は容量内で、`saba check` を通過します。招待発行ボタンIDの再利用は別メッセージ・同一ハンドラのため問題ありません。
- **額縁生成 `frame_image`（v0.21.0）**: 素材なしで額縁を生成する組み込みが追加されましたが、現行nightcalm 5体に額縁・画像加工コマンドは無く、置き換え対象（`overlay_image` 等の使用箇所）もありません。現行コマンド集合から外れる新コマンドは追加せず、未使用であることを明記します。
- **その他**: 部品なし送信・`overwrites`代入・mediaチャンネル作成・フォーラムタグ編集／削除・イベントハンドラ失敗の波及は本体側の修正で、試作側に該当する回避策はありませんでした（フォーラムはチケット記録の `create_forum_post` のみ使用）。録音ファイル削除操作はv0.21.0時点では本体に無く残件でした（v0.24.0で解消、下記）。

## v0.24.0への追随（実接続の堅牢化）

- **`delete_recording`（録音ファイル削除）**: 言ノ葉・紡言の残件だった録音ファイル削除が本体に入りました。`keep_recording` で保持した録音を、文字起こしの成功・失敗のどちらでも `recording_end` の最後に削除し、投稿先未設定・チャンネル不在で送れなかった場合も削除します。削除失敗はログだけにし、結果送信を巻き戻しません。`recordings/` の掃除を運用側へ残す前提は解消しました。
- **永続部品の登録漏れ解消・容量分割**: プログラム全体の再帰走査で try/catch・for/while・ページ内の部品も登録され、容量（5行）超過分は複数Viewへ分割されます。星燈のゲームパネル・ロールパネル・募集等の部品は従来どおりで、試作側の回避策はありませんでした。
- **ボタン・選択の連打ロック**: 同じ部品・メッセージ・人の同時実行が本体側で1つに絞られます。試作側に手書きの連打防止は無く、変更不要でした（ゲームのセッション消費等は仕様として残します）。
- **Bot権限ゲートのチャンネル権限上書き反映・チャンネル種別の事前判定**: `bot_permission` 判定がチャンネル上書きを反映し、send先の種別不一致は事前に日本語エラーで弾かれます。試作側に手書きの種別判定は無く、変更不要でした。
- **画像処理の別スレッド化・展開爆弾対策、音声競合の直列化、コマンド同期失敗時の起動継続**: いずれも本体側で効きます。言ノ葉・紡言の読み上げ・録音まわりも試作側の変更は不要でした。

## 新機能の使い方（第15〜20段階）

- **`bot_permission`（Bot権限だけの宣言）**: 実行者には権限を要求せず、コマンドは全員に見えます。星燈の `/buy`・ロールパネル・チケット開設／close・月隠れ相談ボタン・招待発行ボタン、影縫のイベント自動化、言ノ葉・紡言の接続・読み上げ・録音はこの形です。
- **env許可リスト＋オーナー確認**: 非秘密の設定だけを bot 宣言の `env allow` に明示し、`env()`／`env_list()` で読みます。トークン・鍵らしい名前は許可しても読めません（シークレットは `bearer_env` 経由）。Botオーナーは `owner_env "NIGHTCALM_OWNER_IDS"` で指定し、星燈 `/owner` は `bot_owner_only` で本人だけが実行できます。未設定の間は誰も実行できません。
- **退出の実効化（第18段階）**: 全5体が `guild_leave enabled` を宣言し、許可外・ブラックリスト対象ギルドへ入ったら `leave_guild` で理由を記録して実際に退出します。星燈 `/owner allow-remove`・`blacklist-add` で現在のサーバーが対象のときも、返信の後に退出します（他サーバーは次回 `guild_join` で退出します）。
- **env override（第18段階）**: 許可・ブラックリストは `env override` 宣言により、環境変数の初期リストも `/owner` から削除印で無効化でき、再度追加で戻ります。変更は共有store側へ入り5体すべてへ効きます（環境変数そのものは書き換えません）。
- **共有store＋共有履歴（第16・18段階）**: `shared` と書いた項目だけが共有SQLiteへ入ります。メンバー ブラックリストを共有し、運営役職登録（`staff_roles`）は星燈・影縫・言ノ葉・紡言で共有します。ゲーム履歴は廃止後も既存データとして残置します。
- **現行版のコマンド名・型（第19段階）**: `/welcome disable` 等（welcome/goodbye/autorole/logs）、`/config reset`・`/guild-config reset`、`/transcribe stop`、role-panelの `title` オプションを現行版の名前へ戻しました。`/dictionary` はオプション順を現行版（target先行）へ戻し、speakerは `integer` 型、transcribe投稿先は `text_channel` 型です。`/ping` と `/owner status` には `bot.ping`／`bot.uptime` を表示します。
- **store辞書型・セッション状態・send戻り値（第20段階）**: 商品・所持品・チケット一覧・ログ設定・スティッキー・VCロビー・読み上げ辞書を文字列詰めから辞書型へ置き換えました。ロールパネル・募集は `send`／`reply` の戻り値（メッセージID）でセッション状態を持ち複数保持でき、辞書にも残して再起動後に復元します。スティッキーはチャンネルごとに複数保持し、保持した旧メッセージIDを消して再投稿します。ブラックジャックは手札をセッションで保持し、手札と合計を表示します。
- **招待追跡（第20段階）**: 星燈・影縫の参加・退出で `invite_join()`／`invite_leave()` を呼び、招待者を特定して記録します。`/invite stats`・`ranking` は `invite_stats_for()`／`invite_stats()` の参加・退出・現在数で集計し、影縫の `invite_join`／`invite_leave` ログも実際に送信します。
- **話者・辞書置換・読み上げ上限（第20段階）**: `/speakers` は `SABA_TTS_URL` 設定時に `tts_speakers()` で実取得し、未設定・失敗時は固定リストへ倒して明記します。辞書置換はサーバー用と自分用を合流（自分用優先）して `replace_dict` の最長一致・二重置換防止で置換します。読み上げ上限は bot 宣言の `speech { max_chars 1000, on_exceed split }` で現行版に合わせています。
- **運営役職判定の共有**: 星燈 `/staff-roles` の登録を共有storeへ入れ、影縫・言ノ葉・紡言の運営判定（サーバー設定変更・サーバー辞書変更・文字起こし開始／停止）にも同じ登録が効きます。サーバー管理権限保持者も従来どおり許可します。
- **チケット記録の改善**: 開いた人・時刻を辞書で保持し、close時に直近の会話要約（最大20件）つきで記録先へ送ります。記録先がフォーラムならフォーラム投稿、それ以外は通常送信です。
- **localhost HTTP**: 星燈 `/ai` は `http allow_local "127.0.0.1:8080"`（プレースホルダのポート）への `http_post` です。実ポートへ差し替えてください。dry-run／テストでは実通信しません。
- **文字起こし実接続**: 言ノ葉・紡言 `/transcribe` は告知つき録音→停止後 `transcribe_file`→投稿先へ送信の形です。実接続は下記 `SABA_STT_*` の設定時だけで、試作では実接続していません。開始・停止の失敗はtry/catchで理由を案内し状態を戻します。録音ファイルは文字起こし後に `delete_recording`（v0.24.0）で削除するため、`recordings/` の掃除は運用側に残りません。

### 共有storeの起動方法

共有するBot全員に同じファイルを渡します。指定しないまま実接続すると起動エラーになります（黙ってBot専用ファイルへは入りません）。dry-run／`saba test` では既定でメモリ内共有です。

```bash
# 💡 5体すべてに同じ共有storeを渡す（パスは例）
SABA_SHARED_STORE_PATH=/var/lib/sabalang/nightcalm-shared.db saba run seito.saba
saba run --shared-store /var/lib/sabalang/nightcalm-shared.db kagenui.saba
# tsuyu / kotonoha / tsumugikoto も同様
```

### 環境変数の一覧と意味（値は書きません）

| 環境変数 | 使うBot | 意味 |
|---|---|---|
| `DISCORD_TOKEN` | 全5体 | Botトークン（本体の仕様。コードへ書かない） |
| `NIGHTCALM_OWNER_IDS` | 全5体 | BotオーナーのユーザーID（カンマ・空白区切りで複数可）。`/owner` の本人確認に使います |
| `NIGHTCALM_ALLOWED_GUILD_IDS` | 全5体 | 許可サーバーの初期リスト（カンマ・空白区切り）。env overrideで `/owner` から追加・削除できます |
| `NIGHTCALM_BLACKLISTED_GUILD_IDS` | 全5体 | ブラックリストサーバーの初期リスト（同上） |
| `YANAGI_API_BASE_URL` | 全5体 | サイトAPIのベースURL。未設定時はheartbeat・通知・取り込みが無効です。実ホストは bot 宣言の `http allow` に設定済みです |
| `NIGHTCALM_TSUYU_NOTIFY_CHANNEL_ID` | 月結 | サイト通知の投稿先チャンネルID。サーバー別設定（`/notify channel`）が無いサーバーだけこの値を使います |
| `NIGHTCALM_SITE_CONTACT_GUILD_IDS` | 星燈 | サイト問い合わせ取り込みの対象サーバーID（カンマ・空白区切り）。指定外のサーバーでは取り込み・書き戻しをしません。未指定時は取り込み無効です |
| `NIGHTCALM_AI_MODEL` | 星燈 | `/ai` のモデル名（省略時は `local-model`） |
| `NIGHTCALM_OMIKUJI_CHANNEL_IDS` | 星燈 | `/omikuji` を引けるチャンネルID（カンマ・空白区切り）。許可外では専用チャンネルへの案内を本人だけに返します。未指定時はどこでも引けません |
| `YANAGI_INTEGRATION_SECRET` | 星燈・月結 | サイトAPI認証シークレット（`bearer_env` 経由。コードからは読めません） |
| `YANAGI_HEARTBEAT_SECRET` | 全5体 | heartbeat認証シークレット（同上） |
| `SABA_SHARED_STORE_PATH` | 全5体 | 共有storeのSQLiteパス（`--shared-store` でも指定可） |
| `SABA_TTS_URL`／`SABA_TTS_COMMAND` | 言ノ葉・紡言 | 読み上げエンジン（VOICEVOX互換URLか外部コマンド）。`SABA_TTS_URL` 設定時は `/speakers` も実取得します |
| `SABA_STT_URL`／`SABA_STT_FORMAT`／`SABA_STT_COMMAND` | 言ノ葉・紡言 | 文字起こしエンジン。`SABA_STT_FORMAT=whisper` でwhisper.cpp形式。未設定時は文字起こし時に日本語エラーで案内します |

### 既存DB移行について

旧SQLiteのコピーを読み取り専用で開き、bot別の取り込みJSONを生成する
`scripts/migrate_legacy_sqlite.py` を使います。対象はサーバー機能設定
（参加・退出、自動ロール、ログ送信先、チケット・月隠れ、運営役職）、
ブラックリスト、ポイント残高と日次・クールダウン状態、サイト連携
カーソルです。ポイント台帳は共有履歴 `game_logs` 用JSONとして別出力し、
未移行の設定キーと他ギルド分・運用表の件数は `report.json` に残ります。
VCカテゴリー別ログは対象カテゴリーごとに複数保持します。

```bash
# 💡 旧DBのコピーから取り込みJSONと報告を生成する
python3 scripts/migrate_legacy_sqlite.py \
  --db /path/to/p1228-copy.db \
  --guild-id <ギルドID> \
  --yaji-role-id <夜司ロールID> \
  --out-dir /path/to/migration-json

# 💡 まずdry-runで検査だけ（書き込みなし）
saba import-store seito.saba --from /path/to/migration-json/seito.json \
  --dry-run --store /var/lib/sabalang/seito.store.db \
  --shared-store /var/lib/sabalang/nightcalm-shared.db
# 💡 問題なければbotごとに取り込む（既存値は見送る）
saba import-store seito.saba --from /path/to/migration-json/seito.json \
  --store /var/lib/sabalang/seito.store.db \
  --shared-store /var/lib/sabalang/nightcalm-shared.db
```

ポイント台帳JSONは `saba import-store` の対象外のため、共有storeの
`sabalang_history` へ移行作業で取り込みます。移行前に旧DBと新storeの
バックアップを取り、コピーで件数と値を検証してから本番へ適用してください。

## 各Botの対応状況

### 星燈（seito.saba）

- 実装済み（近似含む）10コマンド全件: `/ping`、`/role-panel`（create/remove＋永続ボタン）、`/omikuji`（1日1回判定・専用チャンネルのみ、`NIGHTCALM_OMIKUJI_CHANNEL_IDS` で指定。籤番号・和歌・願い事などの8項目・開運色／アイテム付きの紙面表示）、`/ticket`（panel/close/reopen/list＋ボタン）、`/tsukigakure`（panel/room/vc）、`/ai`（同一マシンllama）、`/invite`（create/stats/ranking/recent/panel）、`/recruit`（create/panel/route set・list・remove・rename・undo）、`/staff-roles`（set/show/clear）、`/owner`（全6サブコマンド）。ゲーム系（`/points`・`/lottery`・`/shop`・`/buy`・`/game`・`/today`・`/random`・`/profile`・`/ranking`）は2026-12-28に廃止し、既存データは残置します。
- schedule 2件: heartbeat（60秒ごと、環境変数の接続先へ送信）とサイト問い合わせ取り込み（カーソル方式でチケット化）。どちらも `YANAGI_API_BASE_URL` 未設定時は無効でログ案内のみです。
- ポイントは影縫と共有storeで共有し、メッセージ報酬は影縫が付与します（二重付与しません）。ブラックリスト対象は便益機能全般（ロールパネル・購入・ゲーム・抽選・招待発行・募集）を拒否し、チケット・月隠れ相談は申立て経路として残します。ゲーム獲得は1日100ptまで・プレイ間隔10秒で、招待リンク発行は宵守・月司以上のみ（1回だけ・24時間有効）です。運営役職・担当ロールはパネル・ショップで配布できません。

### 影縫（kagenui.saba）

- 実装済み: 6コマンド全件。`/autorole`・`/logs`・`/sticky`・`/vc-auto`・`/blacklist`・`/ops`（あいさつ・退出文の文面／送信先／無効化を含む）。ゲーム系（`/game-config`・`/game-points`・`/game-logs`・`/game-stats`）と投稿時ポイント付与は2026-12-28に廃止し、既存データは残置します。
- イベント自動化: 参加/退出通知、自動ロール付与、各種ログ（メッセージ編集/削除/一括削除、メンバー参加/退出、ロール変更、VC入退室・移動、スレッド作成、招待作成、招待経由の参加/退出）、スティッキー再投稿（既定5件・30秒間引き、`every_post`指定時は投稿のたびに最下部へ追随。占有を取って旧投稿と同文の残留重複をすべて消してから投稿し、削除失敗時は見送る。5分ごとの定期照合でも重複を最新1件だけ残して掃除）、VC自動作成（ユーザー名/採番方式、空VC削除）、投稿ポイント付与（共有storeへ入り星燈の残高へ反映）。削除ログは本文の抜粋に加え、添付（名前・形式・大きさ・解像度・長さ）と埋め込み・スタンプ・返信元等の内訳を出し、画像・動画・音声は上限内（1件8MB・合計16MB・最大4件）なら投稿時に一時保存（記録は3日で失効）して削除時にログへ再添付します。一時保存先は `SABA_AUDIO_DIR` 配下の `delete-log-cache/` で、古いファイルは運用側で定期削除してください。編集ログは本文編集・添付削除・埋め込み削除や内容変更を記録し、リンク投稿へDiscordが後から付ける埋め込み自動展開だけでは出しません。全ログ報種でメンバー・チャンネル・対象・実行者・理由・本文等をラベルで切り分け、ユーザーとチャンネルは表示名・ユーザー名（チャンネル名）とメンションを併記して、メンションが解決されなくても名前が分かる形にします（名前が取れない場合は退会済み等の可能性を明記）。削除・編集ログの本文は引用ブロック、補足は空行と見出しで分け、メンション先は件数ではなく名前で出します。埋め込みURLは単独行で出して補足までリンク化されないようにします。
- 許可ギルド判定（env override）とブラックリスト実効（自動ロール除外＋星燈側の拒否）、許可外ギルドからの退出に対応済みです。

### 月結（tsuyu.saba）

- コマンド0件。schedule 2件（site_poll・heartbeat、各1分間隔）。
- site_poll: 種別別カーソル（過去分を送らない初期化）、環境変数のベースURLへの `http_get`＋`bearer_env` によるBearer指定、通知先チャンネルIDは環境変数優先（guild storeは予備）、1件送信ごとにカーソル前進、失敗回数記録。未設定時は送信せずログで案内します。
- heartbeat: 環境変数のベースURLへの `http_post`。未設定時は無効でログ案内のみです。
- 接続先ホストは実ホスト設定済みで、実接続は未実施です。許可外ギルドからは退出します。

### 言ノ葉・紡言（kotonoha.saba / tsumugikoto.saba）

- 実装済み: 各7コマンド。`/join`・`/leave`、`/say`（辞書適用後に `speak`、上限1000字・分割）、`/config`（user／guild の show/set/reset、サーバー→個人の順に解決、speakerはinteger型）、`/dictionary`（add/remove/list、target先行、辞書型＋`replace_dict`）、`/speakers`（`tts_speakers` 実取得、未設定時は固定リストへ倒して明記）、`/transcribe`（start/stop/status、投稿先はtext_channel型。告知つき録音→`transcribe_file`→投稿先へ送信、実接続は `SABA_STT_*` 設定時）。メッセージ自動読み上げ（Botと同じVCの参加者の発言のみ、対象チャンネル設定可）と、VC空室時の自動退出も書いています。
- サーバー設定変更・サーバー辞書変更は、星燈 `/staff-roles` の登録を共有した運営役職判定です。文字起こし開始はBotと同じVCの参加者のみ、停止は開始者・VC参加者・運営役職のみです。
- 録音ファイルは `keep_recording` で保持し、文字起こし後（成功・失敗とも）に `delete_recording` で削除します。開始・停止失敗時は理由を案内し、開始要求の状態を戻します。

## v0.39.4への追随

- 本体を v0.39.2 から v0.39.4（`4e30210948ea564399a2cdbfe1cc7427f133a733`）へ更新しました。固定は `sabalang-version.txt` と `requirements.lock.txt` が正本で、推移的依存19件は変更ありません。
- 全7 IR VM の `property` 評価順バグが修正され、`attachment.size` など実フィールド（`size` / `length` / `count`）がキー数（`19` 等）より先に返されるようになりました。これにより添付サイズ表記と `reattach_files(msg)` の合計 16 MB ガードが正常動作します。
- PR #93 で入れていた `parts/kagenui/log_mask.saba` の `att.size != 19` 暫定抑止を削除しました。本当に 19 B の添付は `19 B` と表示されます。
- `v0.39.3` の Rust 単体版音声サイドカー堅牢化（話者別独立 Ogg/Opus デコーダ、`SIGTERM`/`SIGINT` グレースフル終了、`verify_token` 有限リトライ、新旧デュアルトークン定数時間比較）も含みます。

## v0.39.2への追随

- 本体を v0.38.0 から v0.39.2 へ更新しました。固定は `sabalang-version.txt` と `requirements.lock.txt`（`sabalang/sabalang` の v0.39.2 コミット）が正本で、推移的依存19件は変更ありません。
- 5体とも文法・IR仕様変更はなく、Python版・Rust単体版のIR出力は v0.38.0 とバイト一致します。`.saba` ファイルの修正は不要です。
- 本体 v0.39.0〜v0.39.2 では `SqliteStore.run_async()` が専用スレッド実行へ移り（イベントループの停止防止）、`v0.39.2` で `asyncio` / `concurrent.futures` を遅延 import 化して起動時の読み込みを抑制しています。

| 項目（実測、arm64 Linux） | v0.38.0 | v0.39.2 | 備考 |
|---|---|---|---|
| `saba test .`（Python版） | 140/140 成功（954.6 ms） | 140/140 成功（969.7 ms） | 変化 +1.6% |
| `saba test .`（Rust単体版） | 137/140 成功（744.8 ms） | 137/140 成功（757.8 ms） | 既知のダミー文脈差3件 |
| `saba test .`（Go単体版） | 138/140 成功（1524.3 ms） | 138/140 成功（1488.6 ms） | 既知のダミー文脈差2件 |
| 5体IR合計サイズ | 5,323,425 B | 5,323,425 B | バイト完全一致 |
| CI用Python回帰スクリプト（25本） | 25/25 成功（26.3 s） | 25/25 成功（25.9 s） | 変化 -1.5% |

## v0.38.0への追随

- 本体を v0.33.0 から v0.38.0 へ更新しました。固定は
  `sabalang-version.txt` と `requirements.lock.txt`
  （`sabalang/sabalang` のv0.38.0コミット）が正本です。
- 本番は公式リリースのRust単体バイナリ
  （`saba-rust-linux-amd64`）を従来のIRパス起動のまま使い、
  IRは5体ともv0.38.0で再コンパイルします。音声は従来どおり
  Python版サイドカー（0.38.0）へ委譲します。

## チケットのボタン基本操作とclosed化

- 本体を v0.33.0 へ更新しました（サイレント送信のため）。
- 星燈チケットはボタン操作が基本です。受付パネルを押すと
  確認画面が出て、チケット内では「担当する」「優先度」
  「取り消す」「閉じる」ボタンで操作します。誤って開いた
  場合は5分以内・発言なしで取り消せ、閲覧のみの
  cancelledチャンネルとして7日間残ります。閉じた・取り消した
  直後は10分間の再作成クールダウンがあります。
- チケットのチャンネル名は、開いている間は `ticket-<id>`、
  閉じたら `closed-<id>`、取り消したら `cancelled-<id>` で、
  状態が変わっても同じidを保ちます（サイト問い合わせ由来も
  同じ形式で、受付番号はトピックと本文に残ります）。
  既存チャンネルは定期保守で旧形式から改名します。
- 通常チケットを閉じると即時削除せず、閲覧のみの
  closedチャンネルへ切り替えて対応済みカテゴリーへ移動し、
  7日後に自動削除します。再オープンもボタンででき、
  名前は `ticket-<id>` へ戻ります。
  月隠れ相談だけは記録を残さない約束のため即時削除で、
  cancelled化もしません。
- 作成時メンション先は専用ロールを設定でき（サイレント）、
  未設定時は従来どおり運営役職へメンションします。
  閲覧範囲は本人と運営全員のままです。
- 未担当24時間で再通知、7日放置で警告のうえ自動close、
  `/ticket list` で運営が一覧を確認できます。

## v0.31.1への追随（公開前テスト指摘の修正）

- 本体を v0.31.1 へ更新し、音声依存へ davey 0.1.7 と
  discord-ext-voice-recv 0.5.2a179 を追加しました
  （discord.py 2.7.1 では davey が無いとVCへ参加できず、
  PyNaClは1.5.0へそろえています）。DAVEで暗号化された
  受信音声の復号は本体側の互換処理で行います。
- 固定メッセージ解除は宵守・月司以上へ是正しました
  （設定は夜司以上のまま）。
- 月隠れボタンは重複開設を止め、担当ロールへ通知します。
  専用VCは閲覧・接続とも全体へdenyし、相談者名が
  見えないようにしました。
- ブラックリストは所有者・月主・Botオーナー・同格以上
  （ランク4同士を含む）を対象にできません。
  `/blacklist show` は対象省略で一覧、指定で1名表示です。

## v0.31.0への追随（埋め込み詳細と5体の改良）

- 本体を v0.24.0 から v0.31.0 へ更新しました。影縫の削除・編集・
  一括削除ログで、埋め込みのフィールド（名前と値の抜粋）・
  フッター・色・画像／サムネイルの有無・著者・タイムスタンプを
  表示します。長文・多数項目は切り詰め、秘匿らしいURLクエリと
  Webhook URLは伏せます。本文が同じでも添付・埋め込みの削除や
  内容変更は記録します（埋め込み自動展開だけの追加は除きます）。
- 5体共通で、heartbeat成功ログを復旧時と60回ごとに間引き、
  未設定警告は1回だけにしました。サイト通知・問い合わせ
  取り込みの未設定警告も1回だけです。起動ログと冒頭コメントの
  「試作」表記を本番の実態へ直しました。
- 言ノ葉・紡言の `/guild-config set` の返信に、読み上げ対象
  チャンネルも表示します。影縫のログ色は種別ごとに統一しました
  （ブラックリスト追加は赤、解除・固定メッセージは緑、VC移動は橙）。
- 影縫のVC移動ログは入室側・退出側の両ジャンル録へ出し
  （送信先が同じ場合は1件だけ）、本文抜粋ではWebhook URL・
  Botトークン・APIキーらしい文字列等を自動で伏せます。
  通常文・短いID・通常のURLはそのまま残します。

## 検証

GitHub ActionsのCIでも、pushとPRごとに本体v0.38.0（コミット固定）で全`.saba`の`saba check`と`saba test .`、回帰検査スクリプトを回します（実Discordへは接続しません）。

偽Discordでの確認に加え、本番（夜凪ギルド）で5体が稼働しています。各コマンド・ボタン・VCの実操作目視は、変更のたびに未確認分を残さないよう確認します。

```bash
for f in seito kagenui tsuyu kotonoha tsumugikoto; do
  saba check $f.saba
done
saba test .
# 140 件成功、0 件失敗（全 140 件）
```

内訳は `saba test .` の出力で確認してください（check/ready/message＋全コマンド・scheduleのダミー実行と期待文字列照合）。

あわせて、同じ共有store（メモリ内）を渡した偽Discordで横断確認しました: 許可外ギルドからの退出、env overrideで初期リストを削除した際の退出と影縫側判定への反映・再追加での復帰、ブラックリスト登録時の退出、星燈のゲーム履歴が影縫 `/game-logs`・`/game-stats` に見えること、招待経由参加の特定と `/invite stats`・`ranking` の集計と退出記録、ロールパネルのセッション保持とロール付け外し、募集の作成と参加、ブラックジャックの手札表示とスタンド判定、スティッキーの再投稿、星燈で登録した運営役職が言ノ葉のサーバー辞書変更に効くこと、`/speakers` のスタブ実取得。

dry-runの例:

```bash
saba run --dry-run seito.saba --command ping
saba run --dry-run seito.saba --command ai --option prompt=hello
saba run --dry-run kotonoha.saba --command join
```

## 残る不足

旧P0と第18〜20段階、v0.20.1〜v0.24.0で解消・確認した項目は [MISSING_FEATURES.md](MISSING_FEATURES.md) の解消済みにまとめました。録音ファイル削除操作の不在はv0.24.0の `delete_recording` で解消しました。残る主なものは、サイトAPIの実ホスト差し替えと応答JSONの調整、実接続の未検証です。
