# soft-research-plan

**柔らかい研究計画**：研究の要素（問い，主張，先行研究，手法，実験…）を1つずつ Markdown のノードに書き，
その関係と「硬さ」（ネタ → 仮 → 検討中 → 確定）を持ったグラフとして研究計画を練るための，手元で動く Web アプリ．
ノードをなぞって書いた研究計画の文章，関連研究のタイムライン，画面へのコメント，画面の中の Claude（Claude Code）の欄がつく．

*A local web app for keeping a research plan as a graph of Markdown nodes with "hardness" (idea → tentative → under discussion → fixed), with the plan text, a literature timeline, comments, and a Claude Code panel. The UI and docs are in Japanese.*

このリポジトリは**下地**である．自分の研究に使うときは，private のリポジトリに写して `docs/` と `references/` を自分の研究に書き換える（下の「使い始め方」）．
`docs/` と `references/` にあるのは架空の研究の例で，研究も文献も実在しない．

## できること

| 画面 | 中身 | 元のファイル |
| --- | --- | --- |
| グラフ（`/plan`） | ノードが物理的な力で動き続けるグラフ．硬いノードほど重く角ばり，柔らかいほど軽く丸く漂う．まとまり，ビュー（視点），研究計画の道筋 | `docs/plan/nodes/*.md`，`groups.yaml`，`views/*.yaml` |
| 研究計画（`/doc/overview.md`） | ノードを一通りなぞった文章．文の末尾のノードは文書の脇に浮かび，線でつながる | `docs/overview.md` |
| 関連研究（`/refs`） | ノードが引く文献とメモのある文献を，年の新しい順に | `references/references.bib`，`references/notes/*.md` |
| ほかの文書（`/doc/<パス>`） | `docs/` の Markdown を節ごとの枠にして見せる．チェックボックスは押すと書き戻す | `docs/**/*.md` |

- **コメント**：どの節・ノードにもコメントを付けられ，Claude にまとめて回収させられる（[claude-dock](https://github.com/AmaneYamaguchi/claude-dock)）．
- **Claude の欄**：右下のボタンで Claude Code と話す．ノードを足す，ビューを直す，文献メモを落合式で要約する，などを頼める．画面はファイルが変わると自分で読み直す．
- **共著者への公開**（任意）：Cloudflare Tunnel と Access で，登録したメールの人だけに見せる（見るだけ／コメントまで／編集まで）．どの権限でも Claude の欄は持ち主だけ．

## 要るもの

- [pixi](https://pixi.sh/)（Python と依存を入れる）
- Claude の欄を使うなら，[Claude Code](https://docs.claude.com/en/docs/claude-code) にログインしてあること（claude-dock は Claude Agent SDK で，その PC の Claude Code の設定のまま動く）
- 共著者に見せるなら，`cloudflared` と Cloudflare のアカウント

## 使い始め方

### 1. 自分のリポジトリを作る

研究計画には未発表のことが入るので，**private のリポジトリ**で使うことを勧める．
GitHub では public のリポジトリの fork を private にできないので，次のどちらかで写す．

- GitHub の **Use this template** → **Create a new repository** で，Private を選ぶ（履歴は付かない）．
- 手元で写す：
  ```sh
  git clone https://github.com/AmaneYamaguchi/soft-research-plan.git my-plan
  cd my-plan
  git remote rename origin upstream          # 後で画面の直しを取り込むため
  git remote add origin <自分の private のリポジトリ>
  git push -u origin main
  ```
  画面の直しを取り込むときは `git pull upstream main`．

研究の中身を git に入れたくないときは，`.gitignore` に `docs/` と `references/` を足す（画面はそのまま動く）．

### 2. 起動する

```sh
pixi run serve            # http://127.0.0.1:8795/
pixi run serve --port 9000
```

待つ口は既定ですべて（`0.0.0.0`）だが，答えるのはこの PC と Tailscale の端末からだけ．ほかの接続元は断る（外に見せるのは下の「共著者に見せる」）．

### 3. 自分の研究に書き換える

1. `docs/plan/nodes/` の例のノードを消し，自分のノードを書く．書き方は [docs/plan/README.md](docs/plan/README.md)．
2. `docs/overview.md` を，ノードをなぞる文章として書き直す．
3. `docs/plan/groups.yaml` と `docs/plan/views/` を書き直す（無くてもよい）．
4. `references/` の例を自分の bib とメモに置き換える．書き方は [references/README.md](references/README.md)．
5. `planner.yaml` の `title` と `storage_prefix` を自分の研究の名前にする．

最初のノードは Claude に置いてもらうのもよい（例：「この研究計画の文書を読んで，docs/plan/README.md の書き方でノードを置いて．硬さは仮以下で」）．

## ノードの書き方（要点）

`docs/plan/nodes/<名前>.md`：

```markdown
---
kind: 問い            # 問題意識／問い／主張／先行研究／手法／プロトタイプ／実験／観察／前提／論点
hardness: 検討中      # ネタ → 仮 → 検討中 → 確定
by: 著者              # 著者／Claude
date: 2026-01-12
refs: [example2024breaks]
groups: [notification]
links:
- to: q-main
  rel: 答える
  hardness: 仮
---
# どんな通知なら，休憩が続くか

本文は Markdown．
```

研究計画の文章からノードへは `[言葉](plan/nodes/<名前>.md)`，文の末尾に脇に浮かべるなら `[](plan/nodes/<名前>.md)`．
詳しくは [docs/plan/README.md](docs/plan/README.md)．

## 設定（`planner.yaml`）

プロジェクトの直下に置く．どの項目も省ける（既定値は `planner/settings.py`）．変えると画面がすぐ読み直す．

```yaml
title: 研究計画               # タブの題，Claude の欄でのアプリの名前
storage_prefix: my-study      # ブラウザに覚える位置などの名前の頭（同じ PC で複数の研究計画を開くときに分ける）
app_note: |                   # Claude の欄への追加の説明（この研究での決まりなど）
  文献の主張には出典を付ける．
dock_mcp: tools/dock_mcp.py:tools  # 任意．Claude の欄に足す道具（MCP）．関数は {名前: MCP サーバ} を返す（claude-dock の extra_mcp）
paths:                        # 場所（プロジェクトの直下から）
  docs: docs
  overview: docs/overview.md  # グラフの「道筋」になる文書
  nodes: docs/plan/nodes
  groups: docs/plan/groups.yaml
  views: docs/plan/views
  notes: references/notes
  bib: references/references.bib
  pdfs: ""                    # 書庫（PAPERS_DIR）に無いときに見る PDF の置き場所
  state: .planner-state       # 共著者に見せる設定（git に入れない）
tabs:                         # 上のタブ．doc は docs/ からの相対．nodes: true の文書はノードの印を出す
  - {name: グラフ, href: /plan, key: plan}
  - {name: 研究計画, doc: overview.md, nodes: true}
  - {name: 関連研究, href: /refs, key: refs}
  - {name: 調査計画, doc: field_plan.md, nodes: true}
  - {gap: true}               # ここから右に寄せる
  - {name: データ, href: "https://example.com/folder", icon: assets/folder.svg, icon_only: true}  # 外へのリンク（新しいタブで開く）．icon は直下からの相対の SVG か PNG．icon_only で名前を隠し，名前は押す前の説明に
  - {name: ミーティング, doc: meetings.md, nodes: true}
meetings:                     # 任意．docs/meetings/<相手>/<YYYY-MM-DD>-<名前>.md を相手ごとのタイムラインにする
  doc: meetings.md
  columns: {coauthors: 共著者, participants: 参加者}
diaries:                      # 任意．作業日誌のタイムライン（/diary）．<dir>/<列>/<YYYY-MM-DD>/ に届いた 1 日分の記録を日付ごと・列ごとに並べる
  dir: ~/inbox                # git の外でよい（~ から書ける）．中身の形は planner/diaries.py の頭
  columns: {a: A さん, b: B さん}
  title: 作業日誌
  short: {efficacy: 自信}     # 尺度の問いの，カードでの短い名前（任意）．タブに {name: 作業日誌, href: /diary, key: diary} を置く
note_implication: この研究    # 文献メモの「## この研究への示唆」の見出しの頭
kinds:                        # ノードの種類：色と，グラフの横の流れでの列（小さいほど左）
  問い: {color: "#c03a5b", column: 1}
  先行研究: {color: "#5b6bbf", column: 3}
```

## ほかのリポジトリから使う（submodule）

研究のリポジトリにほかのもの（実装，データの記録など）もあるときは，このリポジトリを submodule として置き，`--root` でその研究のリポジトリを読ませる．

```sh
git submodule add https://github.com/AmaneYamaguchi/soft-research-plan.git external/soft-research-plan
```

研究のリポジトリの `pixi.toml`：

```toml
[dependencies]
python = "3.12.*"
markdown-it-py = "*"
mdit-py-plugins = "*"
pyyaml = ">=6.0.3,<7"

[pypi-dependencies]
claude-dock = { git = "https://github.com/AmaneYamaguchi/claude-dock.git" }

[tasks]
serve = "python external/soft-research-plan/planner/server.py --root ."
```

研究のリポジトリの直下に `planner.yaml`，`docs/`，`references/` を置く（場所は `paths` で変えられる）．
`--root` の代わりに環境変数 `PLANNER_ROOT` でもよい．コメントは `<root>/.claude-dock/` に溜まる（git に入れない）．

## 論文の PDF

PDF はリポジトリに入れず，PC（ユーザ）ごとの書庫に `<bibkey>.pdf` の名前で置く．場所は環境変数 `PAPERS_DIR`（無ければ `~/papers`）．
文献メモのページと関連研究に「PDF を開く」が出る（持ち主と edit の権限の人だけ）．

## 共著者に見せる（任意）

この PC から Cloudflare の名前付きトンネルを張り，Cloudflare Access（メールに届く One-time PIN）を通った人のうち，登録したメールの人だけを入れる．

1. Cloudflare で名前付きトンネルを作り，公開する名前（例 `plan.example.org`）を `http://127.0.0.1:8795` に向ける．
2. その名前に Cloudflare Access のアプリを作り，One-time PIN でログインさせる．アプリの AUD タグを控える．
3. `.planner-state/access.json`（git に入れない）を書く：
   ```json
   {"team": "<チーム名>.cloudflareaccess.com", "aud": "<AUD タグ>",
    "tunnel": "<トンネルの名前>", "url": "https://plan.example.org",
    "users": {"someone@example.com": {"role": "comment", "name": "表示名"}},
    "domains": {"example.ac.jp": "view"},
    "owner": {"name": "自分の名前", "devices": {"<端末の名前の一部>": "自宅"}}}
   ```
4. `pixi run serve` すると，トンネルも一緒に立つ（止めると一緒に止まる）．

権限は `view`（見るだけ），`comment`（コメントを書く），`edit`（タスクの状態，文書のチェックボックス，PDF）．
外から来た人には，どの権限でも Claude の欄を出さない．Access の署名（`Cf-Access-Jwt-Assertion`）を確かめられない要求は断る．

## 構成

```
planner/            画面（Python の標準の http.server ＋ 素の JavaScript）
  server.py         起動，権限
  pages.py          文書・グラフ・関連研究の HTML（直すと起動し直さずに効く）
  settings.py       プロジェクトの場所と planner.yaml
  access.py         共著者（Cloudflare Access）の見分けと権限
  plan.js           グラフ
  flow.js           研究計画の脇のノード
  nodepop.js        文書の中でノードを押すと開く札
  fonts/            硬さの字体（SIL OFL 1.1）
  tests/            pixi run test
docs/               研究計画（例）
references/         文献（例）
planner.yaml        設定
```

## 試験

```sh
pixi run test
```

## Claude（や他の LLM）へ

- 研究計画の中身は `docs/` と `references/` のファイルそのもの．画面を直すのではなく，ファイルを直す．
- ノードを足すときは `docs/plan/README.md` の書き方に従い，`by: Claude`，硬さは「仮」以下にする（人が認めたら上げる）．
- 画面のコードは `planner/`．研究固有のこと（タブ，説明，色）はコードに書かず `planner.yaml` に書く．

## ライセンス

MIT（`LICENSE`）．`planner/fonts/` の字体は SIL Open Font License 1.1（`planner/fonts/OFL-*.txt`）．
