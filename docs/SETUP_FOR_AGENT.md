# SETUP_FOR_AGENT — paper-research セットアップ手順

> **この文書は、メンバーのコーディングエージェント（Claude Code / Codex / Antigravity）が読んで実行するための手順書です。**
> ターミナルでできる設定は、ここに沿ってすべて自動で実行してください。人手が要るのは `MANUAL_STEPS.md` の項目（Chrome 拡張、Zotero、EZproxy ログイン）だけです。
> 再実行しても壊れないように進め、各ステップの最後に確認を入れてください。

対象: **京都大学のメンバー**。EZproxy は Kyoto-U 固定（`kyoto-u.idm.oclc.org`）です。

---

## 0. 前提ツール

必要: `python3`, `git`。探索と検証は、スキルに同梱した `scripts/paper_lookup.py`（標準ライブラリだけ）で動くので、MCP の登録も `node` や `uv` も要りません。`node`（npx）が要るのは、保存の手順で使う Playwright の MCP を動かすときだけです。

```bash
for c in python3 git; do command -v "$c" >/dev/null && echo "OK: $c" || echo "MISSING: $c"; done
```

不足していれば、環境に合わせて入れる（macOS の例）:

```bash
brew install python git             # Homebrew の場合
mise use -g python@latest           # mise を使っている場合
```

python3 がどうしても入らない場合だけ、手を止めてユーザーに相談する。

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

## 2. OpenAlex の API キーを用意する（推奨）

キーがなくても動きますが、キーなしの利用者は、同じ IP アドレスの全員で1日 $0.10 の予算を分け合います（検索1回は $0.001）。使い切ると、リクエストが失敗します。無料のキーを取ると、自分専用の予算になります。

1. <https://openalex.org/settings/api> で無料のキーを発行する（メールアドレスの確認が要る。**キーの発行はユーザー本人が行う**）。
2. 環境変数 `OPENALEX_API_KEY` に入れる。ローカル専用のシークレットを置く場所（例: `~/.config/mise/config.local.toml` の `[env]`）に書き、手順書やリポジトリには書かない。
3. 連絡先のメールを `OPENALEX_MAILTO`（または `PAPER_RESEARCH_EMAIL`）に入れると、礼儀正しいリクエスト用の枠で処理される（任意）。

スクリプトはキーを環境変数から読み、出力にもエラー文にも出しません。

---

## 3. 疎通確認（必須）

スクリプトを1回ずつ呼び、応答を確かめる（Zotero は不要）。`<skill-root>` は手順1で入れた `paper-research` のディレクトリ:

```bash
S=<skill-root>/scripts/paper_lookup.py
python3 $S crossref doi 10.1103/PhysRevX.13.041043
# title が "Enhanced Associative Memory" で始まる
python3 $S arxiv search "attention" --max-results 1
# results が1件返る
python3 $S openalex search "attention" --max-results 1
# results が1件返る（失敗したら OPENALEX_API_KEY を確かめる）
python3 $S verify --doi 10.1371/journal.pone.0000308 --author Piwowar --year 2007
# "verdict": "verified"
python3 <skill-root>/scripts/resolve_oa_pdf.py --doi 10.1038/s41586-021-03819-2 --email "<京大メール>"
# is_oa: true と pdf_url が返れば OK
python3 <skill-root>/scripts/pmc_oa.py --doi 10.1371/journal.pone.0000308
# in_pmc: true と pdf_url が返れば OK
```

---

## 4. 完了条件

- エージェントのスキル一覧に `paper-research` が出る。
- `paper_lookup.py` の4つの確認（Crossref、arXiv、OpenAlex、verify）が通る。
- `resolve_oa_pdf.py` と `pmc_oa.py` が PDF の URL を返す。
- 残りは `MANUAL_STEPS.md`（Chrome 拡張、Zotero、EZproxy ログイン）を人が行う。
