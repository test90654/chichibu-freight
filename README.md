# 秩父鉄道 貨物ダイヤグラム＋撮影空模様

秩父鉄道の鉱石列車（武州原谷・影森 → 三ヶ尻）のダイヤグラムと時刻表に、撮影向けの空模様を並べたページです。
判定のしくみは [rail-sky](https://github.com/test90654/rail-sky) と同じです。

- **ダッシュボード**：`index.html`。開くたびにブラウザが最新の予報（気象庁モデル、Open-Meteo経由）を取得します。
  予報の日を選ぶと、寄居・長瀞・親鼻・和銅黒谷・秩父の時間ごとの空模様と、その駅を通る貨物の時刻が出ます。
  ダイヤも平日／土休日に自動で切り替わります（祝日は考慮していません）。
- **通知**：GitHub Actions が毎日 20:53 に `notify.py` を実行し、休みの日（`config.json` の `weekdays`）の空模様と
  日中に通る貨物の時刻を ntfy アプリへプッシュします（メールも任意）。

## セットアップ

1. **ダッシュボード公開**：Settings → Pages → Branch を `main` / `/(root)` にして Save。
   数分後に https://test90654.github.io/chichibu-freight/ で見られます。
2. **スマホ通知**：Settings → Secrets and variables → Actions で `NTFY_TOPIC` を登録（rail-sky と同じトピックでも可）。
   メールも欲しい場合は `MAIL_TO`、`SMTP_USER`、`SMTP_PASS` を登録。
3. Actions タブ → chichibu-freight-notify → Run workflow で試し送信。

## データ

- `freight.json`：貨物列車の時刻（分単位、0時からの通算）。
  - 武川〜影森：電鉄倶楽部「秩父鉄道運用表（推定）」（平日＝令和8年1月現在、休日＝令和7年11月現在）のスジを図から読み取ったもの（±1〜2分）。
  - 三ヶ尻〜武川：とれすじ「秩父鉄道 貨物列車スジ」2024年度版（2026年版と照合）の所要時間で補完。
  - 平日7403の和銅黒谷 11:24–11:28 は 2026年11月27日の実見。
  - 7307・臨7108 は運用表に記載がないため時刻表の時刻（`src: "tt-nopdf"`）。
- いずれも非公式資料で、秩父鉄道の公式発表ではありません。臨時・臨時扱いの列車は運転しない日が多く、運休もあります。

## 調整

- 休みの曜日：`config.json` の `weekdays`（0=日 … 6=土）。
- 撮影地：`locations` に名前・`station`（`freight.json` の駅名。武州原谷は「原谷」）・緯度経度を追加。
- 通知時刻：`.github/workflows/notify.yml` の cron（UTC表記。JST−9時間）。
