# Changelog

## 1.1.0 — 2026-12-09

探索と検証の4つの MCP（arxiv / openalex / crossref / doi）を、スキルに同梱するスクリプト `scripts/paper_lookup.py` に置き換えた。エージェントごとの MCP 登録、`doi-mcp` のローカルビルド、`node` と `uv` への依存が要らなくなり、スキルを配るだけで探索と検証が動く。

### Added

- `scripts/paper_lookup.py`: 標準ライブラリだけの単体スクリプト。
  - `arxiv search|get`、`openalex search|get|cites|related|entity`、`crossref doi|search`。出力は `references/verification.md` の候補オブジェクトと同じ形の JSON。
  - `verify`: DOI（または タイトル + 著者 + 年）を、DOI リゾルバ（DataCite を含む）・Crossref・OpenAlex・arXiv と照合し、`verified` / `resolved` / `needs-human-check` / `mismatch` / `unresolved` の判定と根拠を返す。タイトルだけの一致は確定させない。撤回フラグや、プレプリントと掲載版の統合も `reasons` に出す。
  - 終了コード: 0 = 成功、3 = 見つからない、4 = 要確認（`verify` のみ）、1 = 失敗（出典の障害、空や DOI でない入力）、2 = コマンドラインの誤り。
- `tests/unit/test_paper_lookup.py`: 実機のレスポンスから切り出した固定データによる、ネットワークなしの単体テスト（約80件）。

- 判定の信頼性（レビューで見つけた不具合の修正）:
  - 出典が1つしか答えなかったとき、`verify` は `verified` / `resolved` にせず `needs-human-check` にする。撤回の判定は文字列ではなく `is_retracted` の値で行う。
  - 空や DOI でない入力は、問い合わせずにエラー（終了コード 1）にする。DOI は末尾の `.` `,` や URL のクエリを除いて正規化する。
  - 著者の照合は、`Piwowar HA`、`Smith`（`John Smith Jr.`）、`山本`（`山本 太郎`）のような引用形式を許す。
  - `verify --title` は arXiv も引く。`unresolved` には、引いた出典と「偽物とは限らない」旨を付ける。
  - arXiv の `AND` / `OR` / `NOT` を演算子として通す。エラー文から連絡先（`mailto=`）とクエリ文字列を除く。
- 使いやすさ: 論文の一覧は既定で短い形（`--full` で完全）、`--max-results` は 25 件まで、コマンド全体の制限時間（`--deadline`、既定 90 秒）、共通オプションをサブコマンドの前後どちらにも置ける。OpenAlex の検索は既定で題名と要旨を対象にする。

### Changed

- `SKILL.md`、`references/discovery.md`、`references/verification.md`、`docs/SETUP_FOR_AGENT.md`、README を、MCP の登録手順からスクリプトの使い方に書き換えた。
- OpenAlex は API キー（`OPENALEX_API_KEY`）を推奨にした。キーなしでは、同じ IP アドレスの利用者全員で1日 $0.10 の予算を分け合う。

### Removed

- `mcp/`（4つの MCP の定義）と、`doi-mcp` のビルド手順。
- 注意: `doi-mcp` は PubMed も照合していたが、`verify` は PubMed を引かない。生物医学の論文の撤回や PMC の収録は、これまでどおり `scripts/pmc_oa.py` で確かめる。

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
