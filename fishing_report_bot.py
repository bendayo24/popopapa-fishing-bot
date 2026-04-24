# ===== 1/3 : imports / config / models =====

import os
import re
import json
import time
import math
import traceback
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, date
from collections import defaultdict, Counter

import requests
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError


# ----------------------------
# 環境変数
# ----------------------------
LINE_TOKEN = "IAYqlIVl9Jh6RcvZ5C+YpHmPUv7B7uxLAU89NPSakzeS/25hb/VWjM70OvmihycYxE/C1ssd0nmdTDMTNQzlu6R6NQ95k5ccLZCuFyc19eAh1Gdx8W+hBjezZa0GdKrf+Ej+TIEaYYOd4qQBohYddQdB04t89/1O/w1cDnyilFU="
USER_ID = "Uf7e227607853d00dc5b4d9614f4761ab"

PLAYWRIGHT_HEADLESS = os.getenv("PLAYWRIGHT_HEADLESS", "true").lower() == "true"
TIMEZONE_LABEL = "JST"

# 任意：InstagramやマックスのURLを足したい時に使う
# 例:
# INSTAGRAM_POST_URLS='["https://www.instagram.com/p/xxxxx/"]'
# MAX_URLS='["https://fishingmax-webshop.jp/..."]'
INSTAGRAM_POST_URLS = json.loads(os.getenv("INSTAGRAM_POST_URLS", "[]"))
MAX_URLS = json.loads(os.getenv("MAX_URLS", "[]"))

# デバッグ用
DEBUG_SAVE_JSON = os.getenv("DEBUG_SAVE_JSON", "false").lower() == "true"


# ----------------------------
# 釣り設定
# ----------------------------
BAIT_KEYWORDS = [
    "イワシ", "カタクチ", "ナブラ", "ボイル", "鳥山",
    "小魚", "ベイト", "トウゴロウ", "シラス", "サッパ"
]

LURE_KEYWORDS = {
    "ジグ": [
        "ジグ", "メタルジグ", "ショアジギ", "ショアジギング",
        "撃投", "コルトスナイパー", "マキマキ", "ムーチョ", "gcontrol"
    ],
    "バイブ": [
        "バイブ", "バイブレーション", "ビッグバッカー", "vj",
        "鉄板", "メタルバイブ"
    ],
    "セットアッパー": [
        "セットアッパー", "set upper", "ミノー", "シンペン"
    ],
}

FISH_ALIASES = {
    "サゴシ": ["サゴシ", "サワラ"],
    "ブリ系": ["ブリ", "メジロ", "ハマチ", "ツバス", "ワラサ", "イナダ"],
    "デカアジ": ["アジ", "尺アジ", "ギガアジ", "メガアジ"],
    "ヒラメ": ["ヒラメ"],
    "マゴチ": ["マゴチ"],
    "ヒラスズキ": ["ヒラスズキ"],
    "アオリイカ": ["アオリイカ"],
    "他イカ": ["コウイカ", "ケンサキ", "ヤリイカ", "スルメイカ", "モンゴウイカ"],
    "エソ": ["エソ"],
}

# まずはサゴシ中心で動くようにしてある
PRIMARY_TARGET = "サゴシ"

# ポポパパ優先スポット
SPOTS = [
    "貝塚人工島",
    "樽井漁港",
    "りんくう公園",
    "和歌山マリーナシティ",
    "煙樹ヶ浜",
    "雑賀崎漁港",
    "田ノ浦漁港",
    "紀ノ川河口",
    "貝塚港",
    "和歌山水軒",
    "岸和田一文字",
    "泉佐野一文字",
    "武庫川一文字",
]

# Anglers のURL
# ここは今すぐ使えるものを入れてる
# サイト構造が変わったらURL差し替えだけでOK
ANGLERS_URLS = [
    {
        "name": "anglers_marina_sagoshi",
        "source": "アングラーズ",
        "spot": "和歌山マリーナシティ",
        "url": "https://anglers.jp/areas/1309/fishes/932/catches",
        "fish": "サゴシ",
    },
    {
        "name": "anglers_kaizuka_sagoshi",
        "source": "アングラーズ",
        "spot": "貝塚人工島",
        "url": "https://anglers.jp/areas/2306/fishes/932/catches",
        "fish": "サゴシ",
    },
]

# 追加で拾いたいならここへ足す
for url in INSTAGRAM_POST_URLS:
    ANGLERS_URLS.append({
        "name": f"insta_seed_{len(ANGLERS_URLS)+1}",
        "source": "インスタ",
        "spot": "",
        "url": url,
        "fish": "",
    })

for url in MAX_URLS:
    ANGLERS_URLS.append({
        "name": f"max_seed_{len(ANGLERS_URLS)+1}",
        "source": "マックス",
        "spot": "",
        "url": url,
        "fish": "",
    })

SOURCE_WEIGHTS = {
    "アングラーズ": 3,
    "インスタ": 2,
    "マックス": 1,
}

# ポポパパ仕様
EXPLOSION_THRESHOLD_7D = 10  # 1週間で10件以上
WIND_IMPOSSIBLE = 7.0        # 7m/s 以上は無理
WIND_GOOD_MIN = 3.0
WIND_GOOD_MAX = 7.0

# 朝マズメ/通常評価
MORNING_START_HOUR = 4
MORNING_END_HOUR = 8

# 風と潮は外部APIに切り替えやすいようスタブ化
# ひとまず環境変数で手入力もできる
CURRENT_WIND = float(os.getenv("CURRENT_WIND", "0"))
TIDE_MOVING = os.getenv("TIDE_MOVING", "true").lower() == "true"


@dataclass
class CatchRecord:
    source: str
    url: str
    spot: str
    fish: str
    caught_date: date | None
    lure_category: str
    bait_hit: bool
    raw_text: str
    weight: int


@dataclass
class SpotEvaluation:
    spot: str
    mode: str
    score: int
    rank: str
    weighted_7d_count: int
    recent_2d_hit: bool
    consecutive_3d_hit: bool
    bait_hit: bool
    lure_priority: list[str]
    comment: str
    catch_count: int


def now_jst() -> datetime:
    return datetime.utcnow() + timedelta(hours=9)


def clean_text(text: str) -> str:
    text = text.replace("\u3000", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n+", "\n", text)
    return text.strip()
# ===== 2/3 : scraping / parsing / helpers =====

def fetch_page_text(url: str, headless: bool = True, timeout_ms: int = 30000) -> str:
    """
    Playwrightでページ本文を取る。
    AnglersはJS必須ページがあるので requests より Playwright 優先。
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=headless)
        page = browser.new_page()
        try:
            page.goto(url, wait_until="networkidle", timeout=timeout_ms)
            time.sleep(2.0)
            body = page.locator("body").inner_text(timeout=timeout_ms)
            return clean_text(body)
        finally:
            browser.close()


def detect_spot(text: str, fallback_spot: str = "") -> str:
    for spot in SPOTS:
        if spot in text:
            return spot
    return fallback_spot


def detect_fish(text: str, fallback_fish: str = "") -> str:
    for canonical, aliases in FISH_ALIASES.items():
        for alias in aliases:
            if alias in text:
                return canonical
    return fallback_fish


def detect_bait(text: str) -> bool:
    return any(keyword in text for keyword in BAIT_KEYWORDS)


def detect_lure_category(text: str) -> str:
    lower = text.lower()
    for category, keywords in LURE_KEYWORDS.items():
        for kw in keywords:
            if kw.lower() in lower:
                return category
    return "不明"


def extract_dates(text: str) -> list[date]:
    """
    2026.04.23
    2026/04/23
    2026年04月23日
    などを拾う
    """
    found = []

    patterns = [
        r"(20\d{2})[./-](\d{1,2})[./-](\d{1,2})",
        r"(20\d{2})年(\d{1,2})月(\d{1,2})日",
    ]

    for pattern in patterns:
        for y, m, d in re.findall(pattern, text):
            try:
                found.append(date(int(y), int(m), int(d)))
            except ValueError:
                pass

    # 重複除去して新しい順
    found = sorted(set(found), reverse=True)
    return found


def split_candidate_blocks(text: str) -> list[str]:
    """
    Anglers本文を雑に分割
    """
    blocks = re.split(
        r"(?:\n{2,}|サゴシの釣果|サワラの釣果|ブリの釣果|メジロの釣果|ハマチの釣果|ツバスの釣果)",
        text
    )
    blocks = [clean_text(b) for b in blocks if clean_text(b)]
    return blocks


def parse_records_from_text(source: str, url: str, raw_text: str, fallback_spot: str = "", fallback_fish: str = "") -> list[CatchRecord]:
    blocks = split_candidate_blocks(raw_text)
    results: list[CatchRecord] = []

    for block in blocks:
        spot = detect_spot(block, fallback_spot)
        fish = detect_fish(block, fallback_fish)
        bait_hit = detect_bait(block)
        lure_category = detect_lure_category(block)
        dates = extract_dates(block)

        # サゴシ関連だけを基本抽出
        if not fish:
            if "サゴシ" in block or "サワラ" in block:
                fish = "サゴシ"

        if not fish:
            continue

        # 日付取れないものはスキップ
        caught_date = dates[0] if dates else None

        results.append(
            CatchRecord(
                source=source,
                url=url,
                spot=spot,
                fish=fish,
                caught_date=caught_date,
                lure_category=lure_category,
                bait_hit=bait_hit,
                raw_text=block[:1200],
                weight=SOURCE_WEIGHTS.get(source, 1),
            )
        )

    return results


def scrape_all_sources() -> list[CatchRecord]:
    all_records: list[CatchRecord] = []

    for target in ANGLERS_URLS:
        url = target["url"]
        source = target["source"]
        fallback_spot = target.get("spot", "")
        fallback_fish = target.get("fish", "")

        try:
            print(f"[SCRAPE] {source} {url}")
            text = fetch_page_text(url, headless=PLAYWRIGHT_HEADLESS)
            records = parse_records_from_text(
                source=source,
                url=url,
                raw_text=text,
                fallback_spot=fallback_spot,
                fallback_fish=fallback_fish,
            )
            all_records.extend(records)
            print(f"[OK] {url} -> {len(records)} records")
        except PlaywrightTimeoutError:
            print(f"[TIMEOUT] {url}")
        except Exception as e:
            print(f"[ERROR] {url} -> {e}")
            traceback.print_exc()

    # 同一URL・同一日付・同一魚種・同一スポットの重複をある程度潰す
    dedup = {}
    for r in all_records:
        key = (
            r.source,
            r.url,
            r.spot,
            r.fish,
            r.caught_date.isoformat() if r.caught_date else "none",
            r.lure_category,
        )
        if key not in dedup:
            dedup[key] = r

    records = list(dedup.values())

    if DEBUG_SAVE_JSON:
        with open("debug_records.json", "w", encoding="utf-8") as f:
            json.dump([asdict(r) for r in records], f, ensure_ascii=False, indent=2, default=str)

    return records


def filter_recent_records(records: list[CatchRecord], days: int = 7, fish: str = PRIMARY_TARGET) -> list[CatchRecord]:
    today = now_jst().date()
    start = today - timedelta(days=days)
    out = []
    for r in records:
        if r.fish != fish:
            continue
        if not r.caught_date:
            continue
        if start <= r.caught_date <= today:
            out.append(r)
    return out


def weighted_count(records: list[CatchRecord]) -> int:
    return sum(r.weight for r in records)


def has_recent_2d_hit(records: list[CatchRecord]) -> bool:
    today = now_jst().date()
    start = today - timedelta(days=2)
    return any(r.caught_date and start <= r.caught_date <= today for r in records)


def has_consecutive_3d_hit(records: list[CatchRecord]) -> bool:
    dates_present = {
        r.caught_date for r in records if r.caught_date is not None
    }
    today = now_jst().date()

    # 過去7日で連続3日あるか
    for i in range(0, 7):
        d1 = today - timedelta(days=i)
        d2 = d1 - timedelta(days=1)
        d3 = d2 - timedelta(days=1)
        if d1 in dates_present and d2 in dates_present and d3 in dates_present:
            return True
    return False


def lure_priority(records: list[CatchRecord]) -> list[str]:
    counter = Counter()
    for r in records:
        if r.lure_category and r.lure_category != "不明":
            counter[r.lure_category] += r.weight

    # 最近の通常優先: ジグ > バイブ > セットアッパー
    fallback_order = ["ジグ", "バイブ", "セットアッパー"]

    if not counter:
        return fallback_order

    ordered = [name for name, _ in counter.most_common()]
    for x in fallback_order:
        if x not in ordered:
            ordered.append(x)
    return ordered[:3]


def calc_mode(records_7d: list[CatchRecord]) -> str:
    return "爆釣" if weighted_count(records_7d) >= EXPLOSION_THRESHOLD_7D else "渋い"
# ===== 3/3 : scoring / line send / main =====

def calc_score_for_spot(spot: str, all_records: list[CatchRecord], wind_speed: float, tide_moving: bool) -> SpotEvaluation:
    spot_records = [
        r for r in all_records
        if r.fish == PRIMARY_TARGET and r.spot == spot
    ]
    recent_7d = filter_recent_records(spot_records, days=7, fish=PRIMARY_TARGET)
    mode = calc_mode(recent_7d)

    score = 0

    recent_2d_hit = has_recent_2d_hit(recent_7d)
    consecutive_3d_hit = has_consecutive_3d_hit(recent_7d)
    bait_hit = any(r.bait_hit for r in recent_7d)

    # ① 釣果密度
    if recent_2d_hit:
        score += 30

    # ② 連続性
    if consecutive_3d_hit:
        score += 20

    # ③ ベイト情報
    if bait_hit:
        score += 15

    # ④ 風
    if wind_speed >= WIND_IMPOSSIBLE:
        score -= 30
    elif WIND_GOOD_MIN <= wind_speed < WIND_GOOD_MAX:
        score += 10
    elif 0 <= wind_speed < WIND_GOOD_MIN:
        if mode == "爆釣":
            score += 10
        else:
            score += 0

    # ⑤ 時間帯
    if mode == "爆釣":
        score += 10
    else:
        score += 15

    # ⑥ 潮
    if tide_moving:
        score += 10

    # 上限下限
    score = max(0, min(100, score))

    # ランク
    if score >= 80:
        rank = "激アツ🔥"
    elif score >= 60:
        rank = "アリ"
    else:
        rank = "厳しい"

    # ルアー優先
    lures = lure_priority(recent_7d)

    # コメント
    if score >= 80:
        comment = "かなり期待値高い。朝マズメ最優先やけど終日チャンスあり"
    elif score >= 60:
        comment = "朝マズメ勝負で行く価値あり"
    else:
        comment = "無理せず様子見推奨"

    return SpotEvaluation(
        spot=spot,
        mode=mode,
        score=score,
        rank=rank,
        weighted_7d_count=weighted_count(recent_7d),
        recent_2d_hit=recent_2d_hit,
        consecutive_3d_hit=consecutive_3d_hit,
        bait_hit=bait_hit,
        lure_priority=lures,
        comment=comment,
        catch_count=len(recent_7d),
    )


def build_line_text(evals: list[SpotEvaluation], all_records: list[CatchRecord], wind_speed: float, tide_moving: bool) -> str:
    lines = []
    today_str = now_jst().strftime("%m/%d")

    lines.append(f"【{today_str} ポポパパ釣果AI】")
    lines.append(f"対象魚：{PRIMARY_TARGET}")
    lines.append(f"風：{wind_speed:.1f}m / 潮：{'動く' if tide_moving else '弱い'}")
    lines.append("")

    # 上位2〜3件を表示
    for ev in sorted(evals, key=lambda x: x.score, reverse=True)[:3]:
        lines.append(f"■{ev.spot}")
        lines.append(f"モード：{ev.mode}")
        lines.append(f"スコア：{ev.score}点 → {ev.rank}")
        lines.append(f"直近7日重み件数：{ev.weighted_7d_count}")
        lines.append(f"直近2日釣果：{'あり' if ev.recent_2d_hit else 'なし'}")
        lines.append(f"3日連続気配：{'あり' if ev.consecutive_3d_hit else 'なし'}")
        lines.append(f"ベイト気配：{'あり' if ev.bait_hit else 'なし'}")
        lines.append("ルアー傾向：")
        for i, lure in enumerate(ev.lure_priority[:3], start=1):
            lines.append(f"{i}位 {lure}")
        lines.append(f"結論：{ev.comment}")
        lines.append("")

    # 直近2日の生データ簡易一覧
    recent2 = []
    start = now_jst().date() - timedelta(days=2)
    for r in all_records:
        if r.fish != PRIMARY_TARGET:
            continue
        if not r.caught_date:
            continue
        if start <= r.caught_date <= now_jst().date():
            recent2.append(r)

    if recent2:
        lines.append("【直近2日メモ】")
        for r in sorted(recent2, key=lambda x: (x.caught_date or date.min), reverse=True)[:8]:
            dt = r.caught_date.strftime("%m/%d") if r.caught_date else "日付不明"
            lure = r.lure_category if r.lure_category else "不明"
            spot = r.spot or "場所不明"
            lines.append(f"・{spot} / {dt} / {r.source} / {PRIMARY_TARGET} / {lure}")

    return "\n".join(lines).strip()


def push_line_message(text: str) -> None:
    if not LINE_TOKEN or not USER_ID:
        raise ValueError("LINE_TOKEN または USER_ID が未設定")

    url = "https://api.line.me/v2/bot/message/push"
    headers = {
        "Authorization": f"Bearer {LINE_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "to": USER_ID,
        "messages": [
            {
                "type": "text",
                "text": text[:5000]  # LINEの長さ対策
            }
        ]
    }

    resp = requests.post(url, headers=headers, json=payload, timeout=30)
    if resp.status_code >= 300:
        raise RuntimeError(f"LINE push失敗: {resp.status_code} {resp.text}")


def main():
    print("[START] fishing report bot")

    all_records = scrape_all_sources()
    print(f"[INFO] total records = {len(all_records)}")

    # サゴシ評価をまず2拠点で出す
    target_spots = ["和歌山マリーナシティ", "貝塚人工島"]

    evals = []
    for spot in target_spots:
        ev = calc_score_for_spot(
            spot=spot,
            all_records=all_records,
            wind_speed=CURRENT_WIND,
            tide_moving=TIDE_MOVING,
        )
        evals.append(ev)

    text = build_line_text(
        evals=evals,
        all_records=all_records,
        wind_speed=CURRENT_WIND,
        tide_moving=TIDE_MOVING,
    )

    print("[LINE MESSAGE]")
    print(text)

    push_line_message(text)
    print("[DONE] sent to LINE")


if __name__ == "__main__":
    main()
