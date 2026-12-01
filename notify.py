#!/usr/bin/env python3
"""秩父鉄道の貨物撮影向けに、休みの日の空模様と貨物の通過時刻を ntfy / メールで通知する。

判定ロジックは rail-sky と同じ（気象庁モデル via Open-Meteo の低・中・上層雲量と降水量）。
外部ライブラリ不要。環境変数は rail-sky と同じ:
  NTFY_TOPIC / NTFY_SERVER / NTFY_TOKEN / MAIL_TO / SMTP_USER / SMTP_PASS / DRY_RUN=1
"""
import datetime as dt
import json
import os
import smtplib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from email.mime.text import MIMEText
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = json.loads((HERE / "config.json").read_text(encoding="utf-8"))
FREIGHT = json.loads((HERE / "freight.json").read_text(encoding="utf-8"))
JST = dt.timezone(dt.timedelta(hours=9))
WD = "月火水木金土日"  # Python weekday(): 0=月
LABEL = {"sun": "晴れ", "partly": "晴れ間", "cloudy": "薄日", "overcast": "曇天",
         "drizzle": "小雨", "rain": "雨"}
# 縦位置（運用表の駅配置）。通過時刻の直線補間に使う
SY = {"三ヶ尻": 118.7, "武川": 130.6, "永田": 138.6, "小前田": 151.8, "桜沢": 156.5, "寄居": 162.0,
      "波久礼": 173.3, "樋口": 186.1, "野上": 193.3, "長瀞": 198.84, "親鼻": 209.4, "皆野": 214.3,
      "和銅黒谷": 222.7, "原谷": 228.1, "大野原": 231.1, "秩父": 238.08, "影森": 251.4}


def effective_cloud(low, mid, high):
    low, mid, high = (v or 0 for v in (low, mid, high))
    return 100 * (1 - (1 - low / 100) * (1 - 0.7 * mid / 100) * (1 - 0.3 * high / 100))


def hour_class(low, mid, high, precip):
    if precip is not None and precip >= 0.5:
        return "rain"
    if precip is not None and precip >= 0.1:
        return "drizzle"
    e = effective_cloud(low, mid, high)
    return "sun" if e < 30 else "partly" if e < 60 else "cloudy" if e < 85 else "overcast"


def day_verdict(classes):
    sun = classes.count("sun") + 0.5 * classes.count("partly")
    wet = classes.count("rain") + 0.5 * classes.count("drizzle")
    if wet >= 3:
        return "✕", "雨"
    if sun >= 5:
        return "◎", "晴れ"
    if sun >= 2:
        return "○", "晴れ間あり"
    if wet >= 1:
        return "△", "曇り時々雨"
    return "△", "曇り"


def time_at(train, station):
    """その駅の時刻(分)。停車なら(着,発)、通過なら(t,t)。記載がなければスジから直線補間。"""
    for s, a, d in train["pts"]:
        if s == station:
            a = d if a is None else a
            return a, d
    y = SY[station]
    p = []
    for s, a, d in train["pts"]:
        if a is not None:
            p.append((a, SY[s]))
        if d is not None and d != a:
            p.append((d, SY[s]))
    for (t1, y1), (t2, y2) in zip(p, p[1:]):
        if y1 != y2 and (y - y1) * (y - y2) <= 0:
            t = t1 + (t2 - t1) * (y - y1) / (y2 - y1)
            return t, t
    return None


def hm(m):
    m = int(round(m))
    return f"{m // 60}:{m % 60:02d}"


def fetch_all(locs):
    q = {
        "latitude": ",".join(str(l["lat"]) for l in locs),
        "longitude": ",".join(str(l["lon"]) for l in locs),
        "hourly": "cloud_cover_low,cloud_cover_mid,cloud_cover_high,precipitation",
        "daily": "sunrise,sunset", "models": "jma_seamless", "timezone": "Asia/Tokyo",
        "forecast_days": CONFIG.get("forecast_days", 7),
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(q)
    err = None
    for wait in (0, 10, 30, 90):
        time.sleep(wait)
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                data = json.load(r)
            return data if isinstance(data, list) else [data]
        except urllib.error.HTTPError as e:
            err = e
            if e.code != 429 and e.code < 500:
                break
        except (urllib.error.URLError, TimeoutError) as e:
            err = e
    raise RuntimeError(f"予報の取得に失敗しました: {err}")


def build_message(data):
    weekdays = set(CONFIG["weekdays"])
    days = [d for d in data[0]["daily"]["time"]
            if dt.date.fromisoformat(d).isoweekday() % 7 in weekdays]
    lines, good_next = [], False
    for n, day in enumerate(days):
        date = dt.date.fromisoformat(day)
        dtype = "hd" if date.weekday() >= 5 else "wd"
        lines.append(f"{date.month}/{date.day}({WD[date.weekday()]}) {'土休日' if dtype == 'hd' else '平日'}ダイヤ")
        for loc, fc in zip(CONFIG["locations"], data):
            h, d = fc["hourly"], fc["daily"]
            k = d["time"].index(day)
            rise, sset = d["sunrise"][k][11:16], d["sunset"][k][11:16]
            hours = {}
            for j, t in enumerate(h["time"]):
                if t[:10] == day and rise[:2] <= t[11:13] <= sset[:2] and h["cloud_cover_low"][j] is not None:
                    hours[int(t[11:13])] = hour_class(h["cloud_cover_low"][j], h["cloud_cover_mid"][j],
                                                      h["cloud_cover_high"][j], h["precipitation"][j])
            if not hours:
                continue
            mark, label = day_verdict(list(hours.values()))
            if n == 0 and mark == "◎":
                good_next = True
            lines.append(f"  {loc['name']} {mark} {label}")
            parts = []
            for t in FREIGHT[dtype]:
                z = time_at(t, loc["station"])
                if not z:
                    continue
                tm = z[0]
                rmin = int(rise[:2]) * 60 + int(rise[3:])
                smin = int(sset[:2]) * 60 + int(sset[3:])
                if not (rmin <= tm <= smin):
                    continue
                c = hours.get(int(tm // 60))
                arrow = "↑" if t["dir"] == "u" else "↓"
                parts.append((tm, f"{arrow}{hm(tm)} {t['no']}{LABEL.get(c, '')}"))
            if parts:
                lines.append("   " + " ".join(p for _, p in sorted(parts)))
    title = "秩父貨物 撮影予報" + (" ◎次の休みは晴れ" if good_next else "")
    return title, "\n".join(lines) or "予報範囲内に休日がありません", good_next


def send_ntfy(title, body, good):
    topic = os.environ.get("NTFY_TOPIC")
    if not topic:
        print("NTFY_TOPIC 未設定のため ntfy 送信をスキップ")
        return
    server = (os.environ.get("NTFY_SERVER") or "https://ntfy.sh").rstrip("/")
    payload = {"topic": topic, "title": title, "message": body,
               "tags": ["sunny" if good else "cloud", "train"], "priority": 4 if good else 3}
    if CONFIG.get("dashboard_url"):
        payload["click"] = CONFIG["dashboard_url"]
    headers = {"Content-Type": "application/json"}
    if os.environ.get("NTFY_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["NTFY_TOKEN"]
    req = urllib.request.Request(server, data=json.dumps(payload).encode("utf-8"), headers=headers)
    urllib.request.urlopen(req, timeout=30).read()


def send_mail(title, body):
    to, user, pw = (os.environ.get(k) for k in ("MAIL_TO", "SMTP_USER", "SMTP_PASS"))
    if not (to and user and pw):
        return
    msg = MIMEText(body + ("\n\n" + CONFIG["dashboard_url"] if CONFIG.get("dashboard_url") else ""),
                   _charset="utf-8")
    msg["Subject"], msg["From"], msg["To"] = title, user, to
    with smtplib.SMTP_SSL(os.environ.get("SMTP_HOST", "smtp.gmail.com"), 465) as s:
        s.login(user, pw)
        s.send_message(msg)


def main():
    data = fetch_all(CONFIG["locations"])
    title, body, good = build_message(data)
    body = f"{body}\n（{dt.datetime.now(JST).strftime('%m/%d %H:%M')} 気象庁モデル）"
    print(title)
    print(body)
    if os.environ.get("DRY_RUN"):
        return
    send_ntfy(title, body, good)
    send_mail(title, body)


if __name__ == "__main__":
    sys.exit(main())
