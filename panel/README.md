# 夜凪運営パネル

夜凪の運営メンバーが、Discordログイン＋TOTP二段階認証で nightcalm の
文面中心設定を確認・変更できるWebサービスです。Python標準ライブラリのみで
動作し、pip依存はありません（単一ファイル `panel.py`）。

## できること（第1段階）

- 影縫: 新しい人が来たときのあいさつ文、人が抜けたときの文、固定文（チャンネルごと）
- 言ノ葉・紡言: 読み上げ辞書（「単語=読み」行単位）、話者番号、話速、音量、自動読み上げの既定
- 星燈: 募集ジャンル名の変更（投稿先チャンネルは保持）
- 変更は差分確認画面を挟む2段階。保存時に現在値を再読し、確認画面で見た値と
  違えば競合として止めます
- 変更履歴（`shared.db` の `ops_history`、コマンド側と共通、最新200件）と取り消し
- 変更・取り消し時に通知チャンネルへメンションなしで投稿（失敗しても変更は成功扱い）
- 閲覧・履歴は夜衛（ランク1）以上、変更・取り消しは夜司（ランク2）以上

設定は nightcalm の store（SQLite）へ直接書き込みます。store はBot側で都度
読まれる前提のため、**Botの再起動は不要**です。

## 認証・安全面

- Discord OAuth2（scope `identify`、PKCE S256、state）
- ログイン後、Botトークンでギルドメンバーを引き、`PANEL_STAFF_ROLES` の
  ロールIDでランク判定（夜衛1・夜司2・宵守/月司3・近侍/月主4、ギルド所有者は4）。
  運営でなければ403
- TOTP: 初回ログイン時に登録（otpauth URI＋手入力用シークレット表示、6桁確認で
  有効化）。シークレットは `PANEL_SECRET` から導出した鍵で認証付き暗号化して
  保存（平文保存なし）。リカバリーコード10個を登録時に発行し、ハッシュ保存・
  1回限り
- セッションはサーバー側（パネルDB）、Cookie は HttpOnly・Secure・SameSite=Lax、
  無操作30分・ログインから12時間で失効。役職ランクは5分ごとにDiscordへ
  再確認し、運営ロールを外れたら即時失効（確認失敗が15分続いても失効）。
  変更操作はTOTP確認から10分以内でなければ再認証を要求
- ログイン試行はIP単位、TOTP試行はユーザー単位でレート制限（5回失敗で15分
  ロック）。接続元IPはX-Forwarded-Forの末尾（Funnel/Serveが付けた実IP）を
  使い、先頭の偽装値は採用しない
- 設定変更と変更履歴の記録は同一トランザクションで原子化（履歴記録に
  失敗したら変更も成立しない）。文面への@everyone・@here・ユーザー/ロール
  メンションは拒否（チャンネルメンションは可）
- 起動時にpanel.dbの整合性スナップショットを `backup/panel-YYYYMMDD.db`
  へ残し、直近7件を保持
- 監査ログ（ログイン成功/失敗、設定変更、取り消し等）をパネルDBへ記録
- フォームにはCSRFトークンを埋め込み、全出力をエスケープ
- OAuth未設定でも起動し、ログイン画面に「準備中（管理者の設定待ち）」と表示。
  `/healthz` は認証なしで `200 {"ok": true}`

## 環境変数

| 変数 | 説明 | 既定 |
|---|---|---|
| `PANEL_PORT` | 待ち受けポート | `8795` |
| `PANEL_DATA_DIR` | パネル自身のDB（`panel.db`）置き場 | `/data/panel` |
| `NIGHTCALM_DATA_DIR` | store DB群（`kagenui.store.db` 等）のディレクトリ | `/data/nightcalm` |
| `DISCORD_CLIENT_ID` | OAuthアプリのクライアントID | （なし） |
| `DISCORD_CLIENT_SECRET` | OAuthアプリのクライアントシークレット | （なし） |
| `PANEL_BASE_URL` | 公開URL（例: `https://example.ts.net`）。OAuthリダイレクトは `<PANEL_BASE_URL>/auth/callback` | （なし） |
| `PANEL_GUILD_ID` | 夜凪ギルドID | （なし） |
| `PANEL_STAFF_ROLES` | JSON: `{"yaei":"id","yaji":"id","yoimori":"id","tsukiji":"id","kinji":"id","tsukishu":"id"}` | `{}` |
| `PANEL_BOT_TOKEN_FILE` | Botトークンのenvファイルパス（`DISCORD_TOKEN=` 行を読む。役職確認・通知用） | （なし） |
| `PANEL_NOTIFY_CHANNEL_ID` | 変更通知の投稿先チャンネルID（空なら通知なし） | （なし） |
| `PANEL_SECRET` | セッション署名・TOTP暗号化鍵の元になる秘密文字列 | （なし） |
| `PANEL_SHARED_DB_NAME` | 共有storeのファイル名（任意。配置が `nightcalm-shared.db` 等の場合に指定） | `shared.db` |

注意:

- `PANEL_SECRET` を変えると、登録済みTOTPシークレットが復号できなくなります
  （全員が再登録になります）。一度決めたら変えないでください。
- Discord Developer Portal 側で、OAuth2のリダイレクトURIに
  `<PANEL_BASE_URL>/auth/callback` を登録してください。
- BotトークンのBotは、夜凪ギルドに参加していて、メンバー取得と通知チャンネルへの
  投稿ができる必要があります。

## 起動（Docker）

```sh
docker build -t yanagi-ops-panel panel/
docker run -d --name yanagi-ops-panel \
  -p 8795:8795 \
  -v /path/to/panel-data:/data/panel \
  -v /path/to/nightcalm-data:/data/nightcalm \
  -v /path/to/bot.env:/run/secrets/bot.env:ro \
  -e PANEL_BASE_URL=https://example.ts.net \
  -e PANEL_GUILD_ID=... \
  -e PANEL_STAFF_ROLES='{"yaei":"...","yaji":"...","yoimori":"...","tsukiji":"...","kinji":"...","tsukishu":"..."}' \
  -e DISCORD_CLIENT_ID=... \
  -e DISCORD_CLIENT_SECRET=... \
  -e PANEL_BOT_TOKEN_FILE=/run/secrets/bot.env \
  -e PANEL_NOTIFY_CHANNEL_ID=... \
  -e PANEL_SECRET=... \
  yanagi-ops-panel
```

公開は Tailscale Funnel 等で `PANEL_PORT` をHTTPS公開する想定です。
Cookie の Secure 属性は、`PANEL_BASE_URL` が `http://localhost` /
`http://127.0.0.1` のときだけ外れます（ローカル開発用）。

store DBへの書き込み権限が必要です（`NIGHTCALM_DATA_DIR` のボリュームは
読み書き可能でマウントしてください）。`updated_at` はepoch秒で更新します。

## テスト

```sh
cd panel
python3 -m unittest
```

TOTP生成・検証、暗号化往復、ランク判定、store読み書きと競合検出、
履歴追記と取り消し、辞書パース等を、一時ディレクトリのダミーDBで検証します。
