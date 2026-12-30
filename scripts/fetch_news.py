#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SSP 수첩 · 회원사 뉴스 수집기 (구글 뉴스 RSS · GitHub Actions에서 하루 2번 실행)

· data/members.json 의 회원사 이름으로 구글 뉴스를 검색해 data/news.json 을 만듭니다.
· 가입·키 발급이 필요 없습니다. 외부 패키지 없이 파이썬 기본 라이브러리만 사용합니다.
· 기사 본문은 저장하지 않고 제목·언론사·날짜·링크만 저장합니다.
· 제외 규칙 (data/news_filter.json 에서 수정 가능) — 웹(회원사용)과 메일(내부 담당자용)의 강도가 다릅니다.
    - competitors : 경쟁사 이름이 제목에 들어간 기사 → 웹에서만 제외 (메일에는 '경쟁사 언급' 표시를 달아 포함)
    - deal_words  : 거래·납품·수주·공급계약 등이 제목에 들어간 기사 → 웹에서만 제외 (메일에는 '계약·거래' 표시를 달아 포함)
    - skip_words  : 주가·종목 추천성 기사 → 웹·메일 모두 제외 (단, mail_keep_words 에 있는 단어는 메일에서만 허용)
    - negative_words / negative_regex : 적자·소송·경영난 등 부정적 기사 → 웹에서만 제외 (메일에는 '부정 이슈' 표시를 달아 포함)
      negative_except 의 단어(흑자전환 등)가 있으면 부정 기사로 보지 않습니다.
    - mail_finance_words : 최대주주·지분율·의결권·주식병합 등 협력사 지배구조·재무 변화 기사 → 웹은 기존대로 제외, 메일에는 '지배구조·재무' 표시를 달아 포함
· 회사별 검색어를 바꾸고 싶으면 members.json 의 해당 회원사에 "news_query": "검색어" 를 추가하세요.
  뉴스가 필요 없는 회사는 "news": false 를 추가하세요.
"""
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

from news_dedupe import is_dup

ROOT = Path(__file__).resolve().parent.parent
MEMBERS = ROOT / "data" / "members.json"
FILTER = ROOT / "data" / "news_filter.json"
REVIEW = ROOT / "data" / "web_review.json"        # 웹 게시 검수 결과: 웹에서만 숨길 기사 목록 (메일에는 영향 없음)
ALIAS = ROOT / "data" / "news_alias.json"        # 회사별 약칭·영문명 (제목에 이 이름이 있어도 해당 회사 기사로 인정)
OUT = ROOT / "data" / "news.json"                 # 웹(회원사용) · 저장소에 올라감
MAIL_OUT = ROOT / "data" / "news_internal.json"   # 메일(내부용, 경쟁사 기사 포함) · 저장소에 올리지 않음

FAIL_MARK = ROOT / "data" / ".fetch_failed"       # 이번 회차 수집이 전부 실패했을 때만 생김 (git add 대상 아님)

KST = timezone(timedelta(hours=9))
DAYS = 90          # 최근 며칠 이내 기사만
PER_COMPANY = 3    # 회사당 최대 건수 (웹)
MAIL_PER_COMPANY = 5   # 회사당 최대 건수 (메일 · 필터가 넓어 후보가 더 많음)
TOTAL = 150        # 전체 최대 건수
REQUEST_GAP = 1.8  # 회사별 검색 사이 대기(초) · 너무 빠르면 구글이 429로 막음
RETRY_WAITS = [10, 20]       # 429 등으로 실패했을 때 다시 시도하기 전 대기(초)
RETRY_BUDGET = 120           # 한 번 실행 전체에서 재시도에 쓸 수 있는 대기 시간 상한(초)
MAX_RUNTIME = 330            # 검색 단계 전체 시간 상한(초) · 넘으면 남은 회사는 이전 기사 유지
BLOCK_LIMIT = 4              # 연속으로 이만큼 실패하면 구글이 막은 것으로 보고 남은 검색을 중단
_retry_spent = 0

DEFAULT_FILTER = {
    "competitors": [
        "LG에너지솔루션", "LG엔솔", "LGES", "LG에너지", "SK온", "SK On", "SKOn",
        "SK이노베이션", "파나소닉", "CATL", "BYD",
    ],
    "deal_words": [
        "납품", "수주", "공급계약", "공급 계약", "계약 체결", "계약", "단일판매", "거래", "거래처",
        "공급 체결", "공급권", "공급 확대", "설비 공급", "장비 공급", "고객사",
    ],
    # 주가 띄우기·종목 추천성 기사 (제목에 있으면 제외)
    "skip_words": [
        "특징주", "추천주", "목표가", "장중수급", "상한가", "순매수", "리포트 브리핑", "종목 포커스", "수혜주", "테마 상승",
        "증시일정", "공매도", "투자분석", "급등", "급락", "클릭 e종목", "오후 이슈", "초전도체",
    ],
    # 신뢰도 낮은 출처 (출처 이름에 포함되면 제외)
    "skip_sources": ["블로그차트", "프리미엄콘텐츠", "TradingView", "Traders Union", "moneystorm", "toss.im", "주달"],
}


def load_filter():
    f = dict(DEFAULT_FILTER)
    if FILTER.exists():
        try:
            f.update(json.loads(FILTER.read_text(encoding="utf-8")))
        except Exception as e:  # 필터 파일이 깨져도 기본값으로 계속
            print("필터 파일 오류, 기본값 사용:", e)
    return f


def short(name):
    return re.sub(r"\((주|유)\)|주식회사|㈜", "", name).strip()


MARKET_TAG = re.compile(r"^\s*[\[(<【]\s*(코스닥|코스피|증시|시황|마감|장중|장마감|특징주|오늘의)")


def is_roundup(title, own, names):
    """여러 종목을 나열하는 시황·종목 소개성 기사인지 구조로 판단 (단어를 하나씩 추가하지 않아도 걸러짐)."""
    if MARKET_TAG.search(title):                      # [코스닥 …] 같은 시황 태그로 시작
        return True
    if title.count("·") >= 3 or title.lower().count(" vs ") >= 2:   # A·B·C·D 나열, A vs B vs C
        return True
    others = [n for n in names if n != own and n in title]          # 다른 회원사 이름이 함께 나열
    if others and title.count("·") >= 2:
        return True
    return False


CAPTION_END = re.compile(r"[가-힣]다\.\s*$|제공\s*$")


def is_caption(title):
    """기사 제목이 아니라 사진 설명 문장인지 판단: '~했다.'처럼 마침표로 끝나는 문장, 또는 '○○ 제공'으로 끝나는 제목"""
    return bool(CAPTION_END.search(title.strip()))


def bing_fields(it):
    """Bing 뉴스 RSS 항목 → (제목, 원문 주소, 언론사). Bing 링크는 중계 주소라 url= 값을 꺼내 원문 주소로 씀."""
    link = (it.findtext("link") or "").strip()
    qs = urllib.parse.parse_qs(urllib.parse.urlparse(link).query)
    real = (qs.get("url") or [""])[0]
    if real.startswith("http"):
        link = real
    source = ""
    for ch in it:                      # <News:Source> (네임스페이스 주소가 검색마다 달라 태그 끝부분으로 찾음)
        if ch.tag.endswith("}Source"):
            source = (ch.text or "").strip()
    return (it.findtext("title") or "").strip(), link, source


def fetch(q, engine="google"):
    if engine == "bing":     # 구글이 막혔을 때 보조로 쓰는 검색 (키 불필요). 기간 제한은 아래에서 날짜로 직접 거름
        url = "https://www.bing.com/news/search?" + urllib.parse.urlencode(
            {"q": q, "format": "rss", "mkt": "ko-KR", "setlang": "ko"}
        )
    else:
        url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
            {"q": q, "hl": "ko", "gl": "KR", "ceid": "KR:ko"}
        )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (SSP-news-bot)"})
    # 429(요청 과다)·일시적 서버 오류는 잠시 쉬었다가 다시 시도하되, 전체 재시도 대기 시간에 상한을 둠
    global _retry_spent
    for wait in RETRY_WAITS + [None]:
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return ET.fromstring(r.read())
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or wait is None or _retry_spent + wait > RETRY_BUDGET:
                raise
            print("  (HTTP %d · %d초 후 재시도)" % (e.code, wait))
            _retry_spent += wait
            time.sleep(wait)
        except (urllib.error.URLError, TimeoutError):
            if wait is None or _retry_spent + wait > RETRY_BUDGET:
                raise
            _retry_spent += wait
            time.sleep(wait)


ARCHIVE_DIR = ROOT / "data" / "news_archive"      # 월별 보관 (월간 소식지용) · 웹용(정제된) 기사만, 제목·언론사·날짜·링크만 저장


def archive_items(items):
    """이번에 모은 웹용 기사를 달별 파일(data/news_archive/YYYY-MM.json)에 누적합니다. 이미 있는 기사는 건너뜁니다."""
    by_month = {}
    for x in items:
        if x.get("date"):
            by_month.setdefault(x["date"][:7], []).append(x)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)

    def k(x):
        return "%s|%s" % (x.get("id", ""), re.sub(r"\W+", "", x.get("title", ""))[:40])

    for ym, arr in sorted(by_month.items()):
        path = ARCHIVE_DIR / (ym + ".json")
        old = []
        if path.exists():
            try:
                old = json.loads(path.read_text(encoding="utf-8")).get("items", [])
            except Exception:
                old = []
        have = {o.get("link") for o in old} | {k(o) for o in old}
        added = 0
        for x in arr:
            if x.get("link") in have or k(x) in have:
                continue
            old.append({f: x.get(f, "") for f in ("id", "company", "title", "source", "date", "link")})
            have.add(x.get("link"))
            have.add(k(x))
            added += 1
        old.sort(key=lambda o: (o.get("date", ""), o.get("company", "")), reverse=True)
        path.write_text(json.dumps({"month": ym, "items": old}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        if added:
            print("월별 보관 %s: 새 기사 %d건 추가 (누적 %d건)" % (ym, added, len(old)))


def main():
    try:
        sys.stdout.reconfigure(line_buffering=True)   # Actions 로그에 진행 상황이 바로 보이게
    except Exception:
        pass
    try:
        FAIL_MARK.unlink()
    except FileNotFoundError:
        pass
    flt = load_filter()
    comp = [c.lower() for c in flt["competitors"]]
    deals = [d.lower() for d in flt["deal_words"]]
    skipw = [d.lower() for d in flt.get("skip_words", [])]
    skips = [d.lower() for d in flt.get("skip_sources", [])]
    mail_keep = set(w.lower() for w in flt.get("mail_keep_words", []))   # 웹에서는 제외하지만 메일에는 허용하는 제외어
    finance = [w.lower() for w in flt.get("mail_finance_words", [])]     # 지배구조·재무 변화 기사: 웹은 기존대로, 메일에는 '지배구조·재무' 표시를 달아 포함
    mail_keep |= set(finance)
    neg_words = [w.lower() for w in flt.get("negative_words", [])]      # 부정적 기사: 웹에서만 제외 (메일에는 '부정 이슈' 표시로 포함)
    neg_except = [w.lower() for w in flt.get("negative_except", [])]     # 이 단어가 있으면 부정 기사로 보지 않음 (흑자전환 등)
    neg_re = [re.compile(p) for p in flt.get("negative_regex", [])]
    hidden = set()       # 검수에서 '웹에는 올리지 않기'로 한 기사 (제목 키의 해시 · 제목 원문은 저장하지 않음)
    if REVIEW.exists():
        try:
            hidden = {str(h.get("h", "")) for h in json.loads(REVIEW.read_text(encoding="utf-8")).get("hide", [])}
        except Exception as e:  # 검수 파일이 깨져도 계속 진행
            print("검수 파일 오류, 무시:", e)
    aliases = {}
    if ALIAS.exists():
        try:
            aliases = {short(k): [str(a).strip() for a in v if str(a).strip()]
                       for k, v in json.loads(ALIAS.read_text(encoding="utf-8")).items() if not k.startswith("_")}
        except Exception as e:  # 약칭 파일이 깨져도 회사명만으로 계속
            print("약칭 파일 오류, 무시:", e)
    data = json.loads(MEMBERS.read_text(encoding="utf-8"))
    names =[short(x["company"]) for x in data["members"] if len(short(x["company"])) >= 3]
    since = datetime.now(KST) - timedelta(days=DAYS)
    # 웹(회원사용)과 메일(내부 임직원용)을 따로 모읍니다. 메일용은 경쟁사 언급 기사를 제외하지 않습니다.
    items, mail_items = [], []
    seen, mail_seen = set(), set()
    all_seen, mail_all_seen = [], []
    ok, fail = 0, 0
    failed_ids = set()   # 끝까지 검색에 실패한 회원사 (이전 기사를 그대로 유지)
    started, streak, stopped = time.time(), 0, False
    g_streak, g_blocked, bing_ok = 0, False, 0   # 구글 연속 실패 횟수 · 구글 차단 판정 · Bing으로 성공한 회사 수

    for m in data["members"]:
        if m.get("news") is False:
            continue
        name = short(m["company"])
        if not stopped and (streak >= BLOCK_LIMIT or time.time() - started > MAX_RUNTIME):
            stopped = True
            print("검색 중단: %s — 남은 회사는 이전 기사를 유지합니다." % (
                "연속 실패(구글 요청 제한)" if streak >= BLOCK_LIMIT else "시간 상한 초과"))
        if stopped:
            fail += 1
            failed_ids.add(m["id"])
            continue
        base = m.get("news_query") or '"%s"' % name
        # 최근 기간으로 한정 (경쟁사 기사는 검색에서 빼지 않고 아래에서 웹용만 걸러냄)
        q = base + " when:%dd" % DAYS
        root, kind = None, "google"
        if not g_blocked:
            try:
                root = fetch(q)
                g_streak = 0
            except Exception as e:
                g_streak += 1
                print("실패(구글):", name, e)
                if g_streak >= BLOCK_LIMIT:
                    g_blocked = True
                    print("구글 뉴스가 막힌 것으로 보고, 남은 회사는 Bing 뉴스로 검색합니다.")
        if root is None:       # 구글 실패 또는 차단 → Bing 뉴스로 보조 검색
            try:
                root, kind = fetch(base, "bing"), "bing"
                bing_ok += 1
            except Exception as e:
                print("실패(Bing):", name, e)
                root = None
        if root is None:
            fail += 1
            streak += 1
            failed_ids.add(m["id"])
            continue
        ok += 1
        streak = 0
        got, mail_got = 0, 0
        for it in root.iter("item"):
            if kind == "bing":
                title, link, source = bing_fields(it)
            else:
                title = (it.findtext("title") or "").strip()
                link = (it.findtext("link") or "").strip()
                src_el = it.find("source")
                source = (src_el.text if src_el is not None else "") or ""
                if source and title.endswith(" - " + source):
                    title = title[: -(len(source) + 3)].strip()
            md = re.match(r"^\[(.*?)\]\(.*\)$", source)   # "[도메인](주소)" 형태면 앞의 글자만 사용
            if md:
                source = md.group(1)
            if not title or not link.startswith("http"):
                continue
            low = title.lower()
            # 제목에 회사명이 있어야 함 (앞 글자가 한글·영문이면 다른 회사 이름의 일부로 보고 제외: 인베스텍 ≠ 베스텍)
            if not any(re.search(r"(?<![0-9A-Za-z가-힣])" + re.escape(n.lower()) + (r"(?![0-9A-Za-z])" if n.isascii() else ""), low)
                       for n in [name] + aliases.get(name, [])):     # 회사명 또는 약칭(data/news_alias.json)
                continue
            if any(s in source.lower() for s in skips):   # 신뢰도 낮은 출처 제외
                continue
            if is_roundup(title, name, names):            # 종목 나열·시황성 구조 제외 (웹·메일 공통)
                continue
            if is_caption(title):                         # 사진 설명 문장형 제목 제외 (웹·메일 공통)
                continue
            # 두 목록의 필터 강도가 다릅니다.
            #  · 웹(회원사용) : 주가·종목 추천성, 거래·납품·계약성, 경쟁사 언급 기사를 모두 제외 (정제된 내용만)
            #  · 메일(내부 담당자용) : 주가·종목 추천성만 제외하고, 거래·납품·계약·경쟁사 기사는 포함 (담당자가 알아야 할 내용)
            skip_hits = [w for w in skipw if w in low]
            mail_skip = any(w not in mail_keep for w in skip_hits)   # mail_keep 에 있는 단어는 메일에서만 허용
            if mail_skip:
                continue
            is_deal = any(d in low for d in deals)
            is_comp = any(c in low for c in comp)
            is_neg = (any(w in low for w in neg_words) or any(p.search(title) for p in neg_re)) \
                and not any(w in low for w in neg_except)
            is_fin = any(w in low for w in finance)
            # 웹: 제외어(skip_words)에 있는 지배구조 단어(최대주주·지분율 등)는 위 skip_hits 로 이미 제외됨.
            # 유상증자·전환사채 같은 자금조달 기사는 웹에도 그대로 둠 (메일에서만 '지배구조·재무' 표시)
            web_ok = not skip_hits and not is_deal and not is_comp and not is_neg
            if web_ok and hashlib.sha1(re.sub(r"\W+", "", title)[:40].encode("utf-8")).hexdigest()[:16] in hidden:
                web_ok = False                           # 검수에서 웹 제외로 판정한 기사 (메일에는 그대로 포함)
            tag = " · ".join(t for t, on in (("경쟁사 언급", is_comp), ("계약·거래", is_deal), ("부정 이슈", is_neg),
                                             ("지배구조·재무", is_fin)) if on)
            try:
                dt = parsedate_to_datetime(it.findtext("pubDate")).astimezone(KST)
            except Exception:
                continue
            if dt < since:
                continue
            key = re.sub(r"\W+", "", title)[:40]
            item = {
                "id": m["id"], "company": m["company"], "title": title,
                "source": (urllib.parse.urlparse(source).hostname or source) if source.startswith("http") else source,
                "date": dt.strftime("%Y-%m-%d"), "ts": int(dt.timestamp()), "link": link,
            }
            # 메일용 (내부 임직원용: 경쟁사·계약·거래 기사 포함) · 같은 사건은 한 건만
            if (mail_got < MAIL_PER_COMPANY or web_ok) and key not in mail_seen:   # 웹에 실리는 기사는 메일에도 항상 포함
                mail_seen.add(key)
                mdup = any(is_dup(item, o) for o in mail_all_seen)
                mail_all_seen.append(item)
                if not mdup:
                    mitem = dict(item)
                    if tag:
                        mitem["tag"] = tag          # 메일에서 '왜 웹에는 없는 기사인지' 작은 표시로 알려 줌
                    mail_items.append(mitem)
                    mail_got += 1
            # 웹용 (회원사용: 정제된 기사만) · 같은 사건은 한 건만
            if web_ok and got < PER_COMPANY and key not in seen:
                seen.add(key)
                dup = any(is_dup(item, o) for o in all_seen)
                all_seen.append(item)
                if not dup:
                    items.append(item)
                    got += 1
            if got >= PER_COMPANY and mail_got >= MAIL_PER_COMPANY:
                break   # (웹 기사는 항상 메일에도 들어가므로 두 조건이 모두 차면 더 볼 필요 없음)
        time.sleep(REQUEST_GAP)

    print("검색 성공 %d (Bing 보조 %d) · 실패 %d · 수집 %d건" % (ok, bing_ok, fail, len(items)))
    if ok == 0:  # 전부 실패하면 기존 파일을 지우지 않음
        # 메일 단계가 "수집 실패"와 "정말 새 뉴스 없음"을 구분하도록 표시 파일을 남김 (저장소에는 올리지 않음)
        try:
            FAIL_MARK.write_text("collect-failed\n", encoding="utf-8")
        except Exception:
            pass
        # 구글 쪽 일시 장애일 수 있으므로 작업을 '실패'로 끝내지 않음 (실패로 끝내면 뒤의 메일 발송 단계가 건너뛰어짐).
        # 메일 단계는 저장소의 기존 news.json 으로 계속 진행하고, 경고만 남깁니다.
        print("모든 검색이 실패해 기존 news.json 을 유지합니다.")
        print("::warning::구글 뉴스 검색이 모두 실패했습니다(요청 제한 또는 일시 장애). 이번 회차는 기존 뉴스를 유지했습니다.")
        return 0
    # 검색에 실패한 회사는 이전 news.json 의 기사를 그대로 가져와 화면에서 사라지지 않게 함
    if failed_ids and OUT.exists():
        try:
            old = json.loads(OUT.read_text(encoding="utf-8")).get("items", [])
        except Exception:
            old = []
        kept = 0
        for o in old:
            if o.get("id") in failed_ids:
                try:
                    o["ts"] = int(datetime.strptime(o["date"], "%Y-%m-%d").replace(tzinfo=KST).timestamp())
                except Exception:
                    continue
                items.append(dict(o))
                mail_items.append(dict(o))
                kept += 1
        print("검색 실패 회사 %d곳의 이전 기사 %d건을 유지했습니다." % (len(failed_ids), kept))
    updated = datetime.now(KST).strftime("%Y-%m-%d %H:%M")
    for lst, path in ((items, OUT), (mail_items, MAIL_OUT)):
        lst.sort(key=lambda x: x["ts"], reverse=True)
        res = []
        for x in lst[:TOTAL]:
            y = dict(x)
            y.pop("ts")
            res.append(y)
        path.write_text(json.dumps({"updated": updated, "items": res}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("웹용 %d건 · 메일용 %d건 (경쟁사 기사 포함, 저장소에는 올리지 않음)" % (len(items), len(mail_items)))
    try:
        archive_items(items)
    except Exception as e:  # 보관 실패가 뉴스 수집·메일을 막지 않도록
        print("월별 보관 중 오류(무시):", e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
