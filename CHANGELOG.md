# Changelog

## 1.0.1 — 2026-12-08

- Codex（`.codex-plugin/`、`.agents/plugins/marketplace.json`）と Antigravity（`.antigravity-plugin/`）のプラグイン定義を追加した。Grok は `.claude-plugin/` をそのまま読む。
- `SKILL.md` に Agent Skills 仕様の `license` と `compatibility` を追加した。
- 英語の README（`README.en.md`）を追加した。

## 1.0.0 — 2026-12-08

`agent-tools` の論文調査バンドル（4スキル）を、一つのスキル `paper-research` にまとめて独立させた。

### Changed

- `paper-research-workflow` と `paper-download-kyoto-u` を一つのスキルにまとめた。判断の流れは `SKILL.md` に、ツールの使い分け・検証規則・Zotero への保存手順は `references/` に分けた。
- 探索の MCP を、検証済みの構成（arxiv / openalex / crossref / doi）に揃えた。

### Added

- `scripts/pmc_oa.py`: DOI / PMID / PMCID から PMC Article Datasets（AWS）を引き、ライセンス、撤回フラグ、PDF の URL を返す。
- Zotero 保存スクリプトの単体テストと結合テスト、CI。
- `docs/verification.md`: 実環境での検証記録。

### Removed

- `ncbi-pmc-skill`: 再配布の許可が確認できないうえ、依存していた PMC OA Web Service が 2026年8月に廃止された。`scripts/pmc_oa.py` で置き換えた。
- `web-search-antigravity`: エージェント内蔵の Web 検索で代わりが利く。
- Semantic Scholar MCP の登録手順: サーバーが stdout にバナーを書くため接続できない。
