# paper-research

[English](README.en.md)

コーディングエージェント（Claude Code / Codex / Antigravity / Grok）に、論文の**探索 → 検証 → 選別 → 保存**を任せるためのスキルです。実在しない DOI や誤った書誌を DOI の照合で取り除き、確かめた論文だけを PDF 付きで Zotero に保存します。有料の論文は、京都大学の EZproxy にログインしたブラウザ経由で取得します。

## インストール

スキル本体は次のどれかで入ります。

```bash
# skills CLI（Claude Code / Codex / Antigravity などに一度に入る）
npx skills add yama662607/paper-research -g -a claude-code -a codex -a antigravity
```

```
# Claude Code のプラグインとして
/plugin marketplace add yama662607/paper-research
/plugin install paper-research@paper-research
```

```bash
# Codex のプラグインとして
codex plugin marketplace add https://github.com/yama662607/paper-research
codex plugin add paper-research@paper-research

# Antigravity のプラグインとして
agy plugin install https://github.com/yama662607/paper-research

# Grok のプラグインとして（--trust はこのプラグインを信頼して入れる指定）
grok plugin install https://github.com/yama662607/paper-research --trust

# agent-config-manager (acm) を使っている場合
acm skill install https://github.com/yama662607/paper-research/tree/main/skills/paper-research
```

探索と検証は、スキルに同梱したスクリプトで動くので、MCP の登録は要りません。ほかに、OpenAlex の API キー（推奨）と、人の手での準備（Chrome 拡張、Zotero、EZproxy ログイン）が要ります。

1. [docs/SETUP_FOR_AGENT.md](docs/SETUP_FOR_AGENT.md) を自分のエージェントに渡し、「読んで実行して」と頼む。疎通確認まで自動で進みます。
2. [docs/MANUAL_STEPS.md](docs/MANUAL_STEPS.md) の人手の作業を済ませる（10〜15分）。

## 使うもの

| 段階 | ツール | 役割 |
|---|---|---|
| 探索 | `scripts/paper_lookup.py arxiv` | arXiv 中心の分野、版、PDF の直リンク |
| 探索 | `scripts/paper_lookup.py openalex` | 一般的な探索、引用関係、著者・機関、OA 状態 |
| 探索 | `scripts/pmc_oa.py` | 生物医学の論文の PMC 収録、ライセンス、撤回フラグ、PDF |
| 検証 | `scripts/paper_lookup.py crossref` / `verify` | DOI から正式な書誌を確かめ、DOI・タイトル・著者・年を複数の DB と照合する |
| 保存 | `scripts/resolve_oa_pdf.py` | Unpaywall で OA の PDF を探す |
| 保存 | `playwright-extension` MCP | EZproxy にログインしたブラウザで有料の PDF を取る |
| 保存 | `scripts/save_to_zotero.py` | Zotero Connector で登録し、PDF を添付する |

探索と検証の道具は、以前は4つの MCP（arxiv / openalex / crossref / doi）でした。1.1.0 から `scripts/paper_lookup.py` に置き換え、スキルに同梱しています（[変更履歴](CHANGELOG.md)、[検証記録](docs/verification.md)）。保存の手順だけは、ログイン済みのブラウザを使うので、`playwright-extension` MCP が要ります。

## 品質の決まり

- **DOI の一致を最優先する。** 確かめられない論文は `[未確認]` として扱い、保存しない。
- **読んだ範囲を正直に書く。** 本文取得 / 要旨のみ / 書誌のみ のどれかを付け、要旨以下の論文を数値や手法の根拠に使わない。
- **撤回された論文**（PMC の `is_retracted`）は必ず伝え、明示的に頼まれない限り保存しない。

## 注意

- EZproxy は京大（`kyoto-u.idm.oclc.org`）に固定しています。
- 保存には、Zotero Desktop の起動、Chrome 拡張、EZproxy へのログインが必要です。
- PMC の OA Web Service（`oa.fcgi`）は 2026年8月に廃止されたため、AWS 上の PMC Article Datasets を使っています。

## 開発

```bash
uv run --no-project --with pytest python -m pytest -q tests/unit tests/integration
claude plugin validate .
```

変更履歴は [CHANGELOG.md](CHANGELOG.md) にあります。ライセンスは MIT です。PMC のデータを使うときは NLM の [利用条件](https://pmc-oa-opendata.s3.amazonaws.com/README.txt) に従ってください。
