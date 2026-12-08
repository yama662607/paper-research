# SETUP_FOR_AGENT — paper-research セットアップ手順

> **この文書は、メンバーのコーディングエージェント（Claude Code / Codex / Antigravity）が読んで実行するための手順書です。**
> ターミナルでできる設定は、ここに沿ってすべて自動で実行してください。人手が要るのは `MANUAL_STEPS.md` の項目（Chrome 拡張、Zotero、EZproxy ログイン）だけです。
> 再実行しても壊れないように進め、各ステップの最後に確認を入れてください。

対象: **京都大学のメンバー**。EZproxy は Kyoto-U 固定（`kyoto-u.idm.oclc.org`）です。

---

## 0. 前提ツール

必要: `python3`, `git`, `node`（npx）, `uv`（uvx）。

```bash
for c in python3 git node npx uv uvx; do command -v "$c" >/dev/null && echo "OK: $c" || echo "MISSING: $c"; done
```

不足していれば、環境に合わせて入れる（macOS の例）:

```bash
mise use -g node@lts uv@latest      # mise を使っている場合
brew install node uv git            # Homebrew の場合
```

node や uv がどうしても入らない場合だけ、手を止めてユーザーに相談する。

---

## 1. スキルを入れる（どれか一つ）

**A. skills CLI（推奨。複数のエージェントに一度に入る）**

```bash
npx skills add yama662607/paper-research -g -a claude-code -a codex -a antigravity
```

使っていないエージェントの `-a` は外す。

**B. Claude Code のプラグインとして入れる**

```
/plugin marketplace add yama662607/paper-research
/plugin install paper-research@paper-research
```

**C. 手で置く**

```bash
git clone --depth 1 https://github.com/yama662607/paper-research "$HOME/.paper-tools/paper-research"
S="$HOME/.paper-tools/paper-research/skills/paper-research"
mkdir -p "$HOME/.claude/skills" && ln -sfn "$S" "$HOME/.claude/skills/paper-research"            # Claude Code
mkdir -p "$HOME/.agents/skills" && ln -sfn "$S" "$HOME/.agents/skills/paper-research"            # Codex
mkdir -p "$HOME/.gemini/config/skills" && ln -sfn "$S" "$HOME/.gemini/config/skills/paper-research"  # Antigravity
```

確認: エージェントのスキル一覧に `paper-research` が出ること。

---

## 2. doi-mcp をローカルでビルドする

`doi-mcp` は npm に公開されていません。`npx github:` で起動すると初回の取得が遅く、MCP の起動がタイムアウトします。一度ビルドして、決まったパスから起動します。

```bash
DEST="$HOME/.paper-tools/doi-mcp"
mkdir -p "$HOME/.paper-tools"
if [ -d "$DEST/.git" ]; then git -C "$DEST" pull --ff-only; else git clone --depth 1 https://github.com/tfscharff/doi-mcp "$DEST"; fi
cd "$DEST" && npm install --no-audit --no-fund && npm run build
test -f "$DEST/dist/index.js" && echo "doi-mcp built: $DEST/dist/index.js"
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"smoke","version":"1"}}}' \
  | node "$DEST/dist/index.js" | head -c 200; echo
```

---

## 3. MCP を登録する（使っているエージェントの節だけ）

| name | command | args | 環境変数（任意） |
|---|---|---|---|
| `arxiv-mcp` | `uvx` | `arxiv-mcp-server` | |
| `openalex-mcp` | `npx` | `-y @cyanheads/openalex-mcp-server` | `OPENALEX_MAILTO`（連絡先メール） |
| `crossref-mcp` | `npx` | `-y @botanicastudios/crossref-mcp` | |
| `doi-mcp` | `node` | `$HOME/.paper-tools/doi-mcp/dist/index.js` | |

Semantic Scholar の MCP は登録しない。公開されているサーバーは stdout にバナーを書くため、どのクライアントからも接続できない（2026-08-11 確認）。同じ役割は `openalex-mcp` が担う。

### 3-A. Claude Code

```bash
claude mcp add arxiv-mcp -s user -- uvx arxiv-mcp-server
claude mcp add openalex-mcp -s user -e OPENALEX_MAILTO="<京大メール>" -- npx -y @cyanheads/openalex-mcp-server
claude mcp add crossref-mcp -s user -- npx -y @botanicastudios/crossref-mcp
claude mcp add doi-mcp -s user -- node "$HOME/.paper-tools/doi-mcp/dist/index.js"
claude mcp list
```

### 3-B. Codex

`~/.codex/config.toml` に追記する（既存の `[mcp_servers.*]` と重複させない）:

```toml
[mcp_servers.arxiv-mcp]
command = "uvx"
args = ["arxiv-mcp-server"]

[mcp_servers.openalex-mcp]
command = "npx"
args = ["-y", "@cyanheads/openalex-mcp-server"]
env = { OPENALEX_MAILTO = "<京大メール>" }

[mcp_servers.crossref-mcp]
command = "npx"
args = ["-y", "@botanicastudios/crossref-mcp"]

[mcp_servers.doi-mcp]
command = "node"
args = ["<HOME>/.paper-tools/doi-mcp/dist/index.js"]   # <HOME> を実際のパスに置き換える
```

### 3-C. Antigravity

`~/.gemini/config/mcp_config.json`（無ければ作る）の `mcpServers` に追記する:

```json
{
  "mcpServers": {
    "arxiv-mcp": { "command": "uvx", "args": ["arxiv-mcp-server"] },
    "openalex-mcp": { "command": "npx", "args": ["-y", "@cyanheads/openalex-mcp-server"], "env": { "OPENALEX_MAILTO": "<京大メール>" } },
    "crossref-mcp": { "command": "npx", "args": ["-y", "@botanicastudios/crossref-mcp"] },
    "doi-mcp": { "command": "node", "args": ["<HOME>/.paper-tools/doi-mcp/dist/index.js"] }
  }
}
```

Antigravity はツールの記述をキャッシュする（`~/.gemini/antigravity-cli/mcp/<name>/`）。追加直後に一覧へ出なくても、設定を先に疑わないこと。

---

## 4. 疎通確認（必須）

各 MCP のツールを1回ずつ呼び、応答を確かめる:

- `crossref-mcp` の `getWorkByDOI("10.1103/PhysRevX.13.041043")` → title が "Enhanced Associative Memory..." で始まる
- `arxiv-mcp` の `search_papers` が応答する
- `openalex-mcp` の `openalex_search_entities` が応答する
- `doi-mcp` の `verifyCitation` が応答する

スクリプトの確認（Zotero は不要）。`<skill-root>` は手順1で入れた `paper-research` のディレクトリ:

```bash
python3 <skill-root>/scripts/resolve_oa_pdf.py --doi 10.1038/s41586-021-03819-2 --email "<京大メール>"
# is_oa: true と pdf_url が返れば OK
python3 <skill-root>/scripts/pmc_oa.py --doi 10.1371/journal.pone.0000308
# in_pmc: true と pdf_url が返れば OK
```

---

## 5. 完了条件

- エージェントのスキル一覧に `paper-research` が出る。
- 4つの MCP が登録され、疎通確認が通る。
- `resolve_oa_pdf.py` と `pmc_oa.py` が PDF の URL を返す。
- 残りは `MANUAL_STEPS.md`（Chrome 拡張、Zotero、EZproxy ログイン）を人が行う。
