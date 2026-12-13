# CLAUDE.md

まず `README.md` を読む．研究計画の書き方は `docs/plan/README.md`，文献メモの書き方は `references/README.md`．

- 研究計画の中身は `docs/` と `references/` のファイルそのもの（画面はそれを見せるだけ）．
- 画面のコードは `planner/`．研究に固有のこと（タブ，Claude への説明，色，場所）はコードに書かず `planner.yaml` に書く．
  このリポジトリは他の人が写して使う下地なので，コードやコメントに特定の人の名前や研究の中身を書かない．
- 試験は `pixi run test`．画面の起動（`pixi run serve`）は持ち主がする．
