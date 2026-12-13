# 研究計画（例）：区切りに合わせた休憩の通知

## この文書の読み方

これは soft-research-plan の**架空の例**である．研究も文献も実在しない．
自分の研究で使うときは，この文書と `plan/nodes/` を書き換える．書き方は [plan/README.md](plan/README.md)．
文の末尾の小さな点はノードで，広い画面では文書の脇に浮かぶ．押すとその場でノードが開く．

## 用語

- 区切り：作業のまとまりが終わったとき（ファイルの保存，会議の終わりなど）．

## 問い

在宅勤務では座りっぱなしになりやすい[](plan/nodes/p-sitting.md)．
この研究は，どんな通知なら休憩が何週間も続くかを問う[](plan/nodes/q-main.md)．

## 先行研究とその限界

短い休憩をこまめに取ると疲れが減ることは知られている[](plan/nodes/lit-breaks-help.md)．
しかし決まった間隔の通知は，数日で無視されるようになる[](plan/nodes/lit-notify-ignored.md)．

## 提案

通知を間隔ではなく[作業の区切り](plan/nodes/c-good-moment.md)に合わせる．
区切りは PC の操作から推定し[](plan/nodes/m-detect-break.md)，ブラウザ拡張として試作する[](plan/nodes/pr-extension.md)．

## 実証方法

間隔の通知と区切りの通知を1週間ずつ使ってもらって比べる[](plan/nodes/e-two-weeks.md)．
ただし「続く」をどう測るかはまだ決めていない[](plan/nodes/i-measure.md)．

- [ ] 測り方を決める
- [ ] 試作を作る
