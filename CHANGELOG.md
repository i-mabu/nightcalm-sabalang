# 📝 更新履歴

## [Unreleased]

- イシュー・プルリクエスト運用を全リポジトリ共通の形へ統一した（小さい話題ごとにイシューを一つ作成し、節目ごとにメモコメントを残す。イシューテンプレート3種、PRテンプレート、ラベル体系、CONTRIBUTINGの明記）。

- 試作のため独自のバージョン・タグ・Releaseは作らず、SabaLang本体の版に追随する。変更は `[Unreleased]` へ記録する。

- READMEを英日二本立てにした（`README.md` 英語・`README.ja.md` 日本語、冒頭に言語切替リンク）。行数表記は陳腐化するため外した

- CIワークフローを追加した。pushとPRで、SabaLang本体v0.22.0
  （タグ固定、discord/image拡張込み）を入れて全`.saba`の
  `saba check`と`saba test .`（偽Discord、実Discordへは接続しない）
  を回す。テスト件数が減った場合と、`.saba`へ実ID・トークンらしい
  値が混ざった場合は失敗として出す
- 言ノ葉と紡言で名前以外の差分が出たらCIで失敗として出すようにした
- `.gitignore`へstore DBのWAL/SHM・`.env.*`・生成フォルダの
  除外を追加した
