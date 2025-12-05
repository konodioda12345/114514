from flask import Blueprint, render_template, jsonify, request
from flask_login import login_required, current_user
from urllib.parse import quote_plus, urlparse, urlunparse, parse_qsl
import re
import requests
from bs4 import BeautifulSoup


bp = Blueprint("main", __name__)


@bp.get("/")
def index():
    return render_template("index.html")


@bp.get("/health")
def health():
    return jsonify({"status": "ok"})


def _normalize_url(u: str):
    try:
        p = urlparse(u)
        qs = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if k.lower() not in {
            "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
            "gclid", "fbclid", "spm", "ref", "referrer", "from", "msclkid"
        }]
        new_q = "&".join([f"{k}={v}" for k, v in qs])
        return urlunparse((p.scheme, p.netloc.lower(), p.path.rstrip("/"), p.params, new_q, ""))
    except Exception:
        return u


def _resolve_final_url(u: str, headers: dict):
    try:
        r = requests.get(u, headers=headers, timeout=8, allow_redirects=True)
        return r.url
    except Exception:
        return u


def _clean_source_text(text: str):
    t = re.sub(r"https?://", "", text or "").strip()
    t = t.replace("›", " ").replace("|", " ").replace("»", " ").strip()
    t = re.sub(r"\s+", " ", t)
    return t


def _source_from_domain(domain: str, path: str):
    d = (domain or "").lower()
    if d.startswith("image.baidu.com"):
        return "百度图片"
    if d.startswith("baike.baidu.com"):
        return "百度百科"
    if d.startswith("tieba.baidu.com"):
        return "百度贴吧"
    if d.startswith("zhidao.baidu.com"):
        return "百度知道"
    if d.startswith("map.baidu.com"):
        return "百度地图"
    if d.startswith("news.baidu.com"):
        return "百度新闻"
    if "ifeng.com" in d:
        return "凤凰网"
    if "people.com.cn" in d:
        return "人民网"
    if "ctrip.com" in d:
        return "携程旅行"
    if "qq.com" in d:
        return "腾讯网"
    if "sina.com.cn" in d:
        return "新浪网"
    if "sohu.com" in d:
        return "搜狐网"
    if "163.com" in d:
        return "网易"
    if "weibo.com" in d:
        return "微博"
    if "xinhuanet.com" in d or "news.cn" in d:
        return "新华网"
    if "cctv.com" in d:
        return "央视网"
    if "baidu.com" in d:
        return "百度"
    return domain


def _extract_source(box, href: str, final_url: str):
    show = box.select_one(".c-showurl") or box.select_one(".c-color-gray")
    text = _clean_source_text(show.get_text(strip=True) if show else "")
    if text:
        m = re.search(r"([\u4e00-\u9fa5A-Za-z0-9]+)", text)
        return m.group(1) if m else text
    target = final_url or href or ""
    try:
        p = urlparse(target)
        return _source_from_domain(p.netloc, p.path)
    except Exception:
        return ""


def fetch_baidu(keyword: str):
    url = f"https://www.baidu.com/s?tn=98010089_dg&ch=22&word={quote_plus(keyword)}"
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Cache-Control": "max-age=0",
        "Connection": "keep-alive",
        "Referer": "https://daohang.qq.com/?fr=hmpage",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "cross-site",
        "Sec-Fetch-User": "?1",
        "Upgrade-Insecure-Requests": "1",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/116.0.5845.97 Safari/537.36 Core/1.116.520.400 QQBrowser/19.2.6473.400",
    }
    resp = requests.get(url, headers=headers, timeout=10)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    items = []
    seen = set()
    for box in soup.select("#content_left .result, #content_left .c-container, .result-op.c-container"):
        a = box.select_one("h3 a") or box.select_one("a")
        title = a.get_text(strip=True) if a else ""
        href = a.get("href") if a else None
        summary_el = box.select_one(".c-abstract") or box.select_one(".content") or box.select_one("p")
        summary = summary_el.get_text(" ", strip=True) if summary_el else ""
        img = box.select_one("img")
        cover = img.get("src") if img else None
        final_url = _resolve_final_url(href, headers) if href else None
        norm_url = _normalize_url(final_url or href or "")
        if norm_url in seen:
            continue
        seen.add(norm_url)
        source = _extract_source(box, href or "", final_url or "")
        if title or norm_url:
            items.append({
                "标题": title,
                "概要": summary,
                "封面": cover,
                "原始URL": norm_url,
                "来源": source,
            })
    return items


@bp.get("/collect")
def collect():
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify({"q": q, "count": 0, "items": []})
    try:
        items = fetch_baidu(q)
        return jsonify({"q": q, "count": len(items), "items": items})
    except Exception as e:
        return jsonify({"q": q, "error": str(e), "items": []}), 500
