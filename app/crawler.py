import urllib.parse
import requests
from bs4 import BeautifulSoup
from urllib.parse import urlparse
import re


def search_baidu(keyword: str, extra_headers: dict | None = None) -> list[dict]:
    q = urllib.parse.quote(keyword)
    url = f"https://www.baidu.com/s?tn=98010089_dg&ch=22&word={q}"
    headers = {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
        "Accept-Encoding": "gzip, deflate, br",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Cache-Control": "max-age=0",
        "Connection": "keep-alive",
        "Host": "www.baidu.com",
        "Referer": "https://daohang.qq.com/?fr=hmpage",
        "Sec-Ch-Ua": '"Not)A;Brand";v="24", "Chromium";v="116"',
        "Sec-Ch-Ua-Mobile": "?0",
        "Sec-Ch-Ua-Platform": '"Windows"',
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "cross-site",
        "Sec-Fetch-User": "?1",
        "Upgrade-Insecure-Requests": "1",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/116.0.5845.97 Safari/537.36 Core/1.116.520.400 QQBrowser/19.2.6473.400",
    }
    if extra_headers:
        headers.update(extra_headers)
    resp = requests.get(url, headers=headers, timeout=10)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    items = []
    for container in soup.select("div.result, div.c-container"):
        title_el = container.select_one("h3 a") or container.select_one("a")
        summary_el = container.select_one("div.c-abstract") or container.select_one("div.c-span-last") or container.select_one("div")
        img_el = container.select_one("img")
        href = title_el.get("href") if title_el else None
        title = title_el.get_text(strip=True) if title_el else None
        summary = summary_el.get_text(strip=True) if summary_el else None
        cover = img_el.get("src") if img_el else None
        source = None
        if href:
            try:
                parsed = urllib.parse.urlparse(href)
                source = parsed.netloc
            except Exception:
                source = None
        items.append({
            "标题": title or "",
            "概要": summary or "",
            "封面": cover or "",
            "原始URL": href or "",
            "来源": source or "",
        })
    return items


def fetch_xinhua_sichuan(keyword: str | None = None, limit: int = 12) -> list[dict]:
    url = "http://sc.news.cn/scyw.htm"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/116.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Connection": "keep-alive",
        "Referer": "http://sc.news.cn/",
    }
    resp = requests.get(url, headers=headers, timeout=10)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    cards = []
    # 常见布局尝试：列表 li > a，或 div 内的 a
    for a in soup.select(".news li a, .list li a, .data li a, .news a, .list a, a"):
        href = a.get("href") or ""
        if not href:
            continue
        if not re.search(r"news\.cn|sc\.news\.cn", href):
            continue
        title = a.get_text(strip=True)
        if not title:
            continue
        parent = a.parent
        img = None
        # 查找附近图片
        img_el = (parent.select_one("img") if hasattr(parent, 'select_one') else None) or soup.select_one(f"img[src*='{href.split('/')[-1].replace('.htm','')}']")
        if img_el:
            img = img_el.get("src")
        cards.append({"title": title, "href": href, "cover": img})
    # 去重
    seen = set()
    items = []
    for c in cards:
        if c["href"] in seen:
            continue
        seen.add(c["href"])
        items.append(c)
        if len(items) >= limit:
            break
    # 可选关键词过滤
    if keyword:
        items = [c for c in items if keyword in c["title"]]
    # 进一步抓取详情以生成概要与封面（尽量）
    results = []
    for c in items:
        summ = ""
        cover = c["cover"]
        try:
            art = requests.get(c["href"], headers=headers, timeout=10)
            if art.status_code == 200:
                asoup = BeautifulSoup(art.text, "html.parser")
                # 优先 meta og:image
                og = asoup.select_one("meta[property='og:image']")
                if og and og.get("content"):
                    cover = og.get("content")
                # 概要从首段落
                p = asoup.select_one("article p, .article p, .content p, .xinhua-content p, p")
                if p:
                    summ = p.get_text(" ", strip=True)
        except Exception:
            pass
        dom = urlparse(c["href"]).netloc
        source = "新华网" if "news.cn" in dom else dom
        results.append({
            "标题": c["title"],
            "概要": summ or "",
            "封面": cover or "",
            "原始URL": c["href"],
            "来源": source,
        })
    return results
