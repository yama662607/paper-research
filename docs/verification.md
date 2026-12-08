# 検証記録

統合前の2つのスキルで、実際の環境に対して確かめた記録です。統合版でもスクリプトと手順は同じです。

## 探索〜検証（旧 paper-research-workflow）

Date: 2026-08-11
Provider: antigravity (agy, gemini-3.6-flash-medium)

### 確認したこと

4 つの MCP を実際に呼ばせて、ワークフローが端から端まで機能することを確認した。
「transformer 以降の効率的な注意機構」で 3 本を探させ、各ツールの役割分担どおりに動いた。

| ツール | 実際に呼ばれた関数 | 役割 |
| --- | --- | --- |
| arxiv-mcp | `search_papers` | 一次スクリーニング、arXiv ID、直リンク PDF |
| openalex-mcp | `openalex_search_entities` | Works ID、OA 状態、引用実績 |
| doi-mcp | `verifyCitation` | 複数 DB 横断でタイトル・著者・年の整合を検証 |
| crossref-mcp | `getWorkByDOI` | 会議採録版の正式 DOI を特定 |

当時のスキル（paper-research-workflow / paper-download-kyoto-u ほか）は
`agy` のスキル一覧に出ることを確認済み。

### 動かなかった点と原因

#### semantic-scholar-mcp は使えない

**サーバーが stdout にバナーを書く。** stdout は MCP の通信路そのものなので、
JSON-RPC 以外を流すとハンドシェイクが壊れ、どのクライアントも接続できない。

```
$ echo '{"jsonrpc":"2.0","id":1,"method":"initialize",...}' | semantic-scholar-mcp serve stdio
⚠️  No Semantic Scholar API key found ...

Available tools:
  • search_paper - Search for papers using Semantic Scholar
  ...
```

切り分けの過程で潰した仮説（いずれも原因ではなかった）:

- MCP SDK 2.0.0 との非互換 — `AttributeError: 'Server' object has no attribute 'list_tools'`。
  `mcp<2` に固定すれば起動はする。しかし接続はできない
- 引数の `<` がシェル解釈される — `mcp==1.20.0` に変えても変化なし
- `uvx --from git+…` の初回ビルドが遅く起動待ちに間に合わない —
  `uv tool install` して絶対パスで叩いても変化なし

**代替として `openalex-mcp` を採用した。** 引用グラフ・著者ネットワーク・OA 状態を
カバーし、役割はほぼ重なる。

#### agy はツール記述をキャッシュする

`~/.gemini/antigravity-cli/mcp/<name>/` に各ツールの JSON が残る。設定から消した
サーバーもキャッシュがある限り「使える」と報告され、逆に一度も起動できていない
サーバーは設定にあっても一覧に出ない。**agy の一覧は現在の設定ではなくキャッシュを
反映している。** 追加直後に見えなくても、設定側を先に疑わないこと。

### 前提

- MCP 4 つ（arxiv-mcp / openalex-mcp / crossref-mcp / doi-mcp）はいずれも API キー不要
- `paper-download-kyoto-u` は京大 EZproxy の資格情報が要る（未検証）

## Zotero への保存（旧 paper-download-kyoto-u）

Date: 2026-08-11
Zotero: 9.0.6 (local API v3)

### 確認したこと

#### OA 経路（Step 0 → 3A）は端から端まで動く

```bash
python3 scripts/resolve_oa_pdf.py --doi 10.1038/s41586-021-03819-2 --email <mail>
→ {"is_oa": true, "pdf_url": "https://www.nature.com/articles/s41586-021-03819-2.pdf", ...}

python3 scripts/save_to_zotero.py --article-url … --pdf-url … --doi …
→ {"status":"success","parent_key":"<item-key>","attachment_key":"<attachment-key>","pdf_source":"url"}
```

Zotero 側で実体を確認:

```
~/Zotero/storage/<attachment-key>/Highly accurate protein structure prediction with AlphaFold.pdf  3.7M
```

Connector の 2 段保存（`saveItems` → `saveAttachment`）が設計どおり動いている。

#### Unpaywall の当たり外れ

| DOI | 結果 |
| --- | --- |
| `10.1038/s41586-021-03819-2` (Nature, OA) | `is_oa: true` + PDF URL。**保存成功** |
| `10.1371/journal.pone.0000308` (PLOS ONE) | `is_oa: true` だが `pdf_url: null` |
| `10.48550/arXiv.2205.14135` (arXiv DOI) | `not in Unpaywall` |

**arXiv の DOI は Unpaywall に載っていない。** arXiv 論文は Unpaywall を経由せず
arXiv の直リンク（`https://arxiv.org/pdf/<id>`）を使うほうが確実。
`is_oa: true` でも `pdf_url` が null になる場合があるので、URL の有無で分岐すること。

#### EZproxy 経路（Step 1〜3B）も動く

有料論文（Science 2006, `10.1126/science.1132195`）で確認した。

```
https://kyoto-u.idm.oclc.org/login?url=https://www.science.org/doi/10.1126/science.1132195
  ↓ プロキシ済みドメインへ
https://www-science-org.kyoto-u.idm.oclc.org/doi/10.1126/science.1132195
  ↓ 認証済みブラウザ内で fetch
/doi/pdf/... → 200 application/pdf 238,304 bytes
  ↓ save_to_zotero.py --pdf-file
~/Zotero/storage/<attachment-key>/...pdf  238k
```

**ログイン状態の作り方。** 京大 SSO のサイト（課題提出システムなど）に一度ログイン
しておけば、EZproxy 側は認証ボタンを押すだけで通る。パスワードの再入力は要らない。
セッションはブラウザプロファイル単位で共有される。

**PDF URL の形。** Science は `/doi/pdf/<doi>` が本体、`/doi/epdf/<doi>` は HTML の
ビューアを返す（`content-type: text/html`）。`content-type` と先頭の `%PDF-` を必ず
確認すること。ランディングページを PDF と誤認して保存する事故はここで起きる。

### 未検証

なし。

### 前提

- Zotero Desktop が起動していること（Connector は `http://127.0.0.1:23119`）
- `--email` は Unpaywall の必須パラメータ（連絡先。認証ではない）
