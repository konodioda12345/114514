from flask import Blueprint, render_template, request, redirect, url_for, jsonify
from flask_login import login_required, current_user
from .models import User, Role, Setting, CollectItem, CollectRule, CollectDetail, AiEngine
from .extensions import db
import threading
import uuid
import json
from .routes import fetch_baidu
from .crawler import fetch_xinhua_sichuan
import requests
from bs4 import BeautifulSoup


bp = Blueprint("admin", __name__)


def is_admin():
    return current_user.is_authenticated and current_user.role and current_user.role.name == "admin"


@bp.before_request
def guard_admin():
    if request.endpoint and request.endpoint.startswith("admin."):
        if not current_user.is_authenticated:
            return redirect(url_for("auth.login"))
        allow_for_user = {
            'admin.health',
            'admin.dashboard',
            'admin.collect_page',
            'admin.collect_start',
            'admin.collect_status',
            'admin.collect_result',
            'admin.collect_save',
            'admin.collect_deep',
            'admin.warehouse_page',
            'admin.warehouse_list',
            'admin.warehouse_analyze',
        }
        if request.endpoint in allow_for_user:
            return None
        if not is_admin():
            return redirect(url_for("main.index"))


@bp.route("/", methods=["GET"], strict_slashes=False)
@login_required
def dashboard():
    return render_template("admin/dashboard.html")


@bp.get('/health')
def health():
    return jsonify({"status": "ok"})


@bp.route("/users", methods=["GET"], strict_slashes=False)
@login_required
def users():
    items = User.query.all()
    return render_template("admin/users.html", items=items)


@bp.route("/roles", methods=["GET"], strict_slashes=False)
@login_required
def roles():
    items = Role.query.all()
    return render_template("admin/roles.html", items=items)


@bp.route("/settings", methods=["GET"], strict_slashes=False)
@login_required
def settings():
    s = Setting.query.first()
    return render_template("admin/settings.html", s=s)


@bp.route("/settings", methods=["POST"], strict_slashes=False)
@login_required
def settings_save():
    app_name = request.form.get("app_name")
    logo_url = request.form.get("logo_url")
    s = Setting.query.first()
    if not s:
        s = Setting(app_name=app_name, logo_url=logo_url)
        db.session.add(s)
    else:
        s.app_name = app_name
        s.logo_url = logo_url
    db.session.commit()
    return redirect(url_for("admin.settings"))


COLLECT_JOBS = {}


@bp.route("/collect", methods=["GET"], strict_slashes=False)
@login_required
def collect_page():
    return render_template("admin/collect.html")


def _run_collect(job_id: str, keyword: str, source: str = "baidu"):
    try:
        COLLECT_JOBS[job_id] = {"percent": 5, "done": False, "items": []}
        if source == "xinhua":
            items = fetch_xinhua_sichuan(keyword)
        else:
            items = fetch_baidu(keyword)
        total = max(len(items), 1)
        acc = []
        for i, it in enumerate(items, 1):
            acc.append(it)
            COLLECT_JOBS[job_id]["percent"] = int(5 + (i / total) * 90)
        COLLECT_JOBS[job_id]["items"] = acc
        COLLECT_JOBS[job_id]["percent"] = 100
        COLLECT_JOBS[job_id]["done"] = True
    except Exception as e:
        COLLECT_JOBS[job_id] = {"percent": 100, "done": True, "error": str(e), "items": []}


@bp.route("/collect/start", methods=["POST"], strict_slashes=False)
@login_required
def collect_start():
    keyword = request.form.get("q", "").strip()
    source = request.form.get("src", "baidu").strip() or "baidu"
    if not keyword:
        return jsonify({"error": "empty"}), 400
    job_id = uuid.uuid4().hex
    t = threading.Thread(target=_run_collect, args=(job_id, keyword, source), daemon=True)
    t.start()
    return jsonify({"job_id": job_id})


@bp.route("/collect/status", methods=["GET"], strict_slashes=False)
@login_required
def collect_status():
    job_id = request.args.get("job_id")
    data = COLLECT_JOBS.get(job_id)
    if not data:
        return jsonify({"percent": 0, "done": True, "items": []})
    return jsonify({"percent": data.get("percent", 0), "done": data.get("done", False)})


@bp.route("/collect/result", methods=["GET"], strict_slashes=False)
@login_required
def collect_result():
    job_id = request.args.get("job_id")
    data = COLLECT_JOBS.get(job_id)
    return jsonify({"items": data.get("items", []) if data else []})


# ===================== 数据仓库管理 =====================
@bp.route("/warehouse", methods=["GET"], strict_slashes=False)
@login_required
def warehouse_page():
    return render_template("admin/warehouse.html")


@bp.get("/warehouse/list")
@login_required
def warehouse_list():
    kw = request.args.get("keyword", "").strip()
    page = request.args.get("page", type=int) or 1
    size = request.args.get("size", type=int) or 10
    q = CollectItem.query
    if kw:
        like = f"%{kw}%"
        q = q.filter(
            db.or_(
                CollectItem.title.like(like),
                CollectItem.summary.like(like),
                CollectItem.keyword.like(like),
                CollectItem.source.like(like),
            )
        )
    total = q.count()
    items = q.order_by(CollectItem.id.desc()).offset((page-1)*size).limit(size).all()
    def to_dict(o: CollectItem):
        has_detail = bool(CollectDetail.query.filter_by(collect_item_id=o.id).first())
        return {
            "id": o.id,
            "关键字": o.keyword,
            "标题": o.title or "",
            "概要": (o.summary or "")[:200],
            "封面": o.cover_url or "",
            "来源": o.source or "",
            "原始URL": o.original_url or "",
            "深度采集": has_detail,
            "创建时间": o.created_at.isoformat() if o.created_at else "",
        }
    return jsonify({"items": [to_dict(i) for i in items], "total": total, "page": page, "size": size})


@bp.post("/warehouse/update")
@login_required
def warehouse_update():
    if not is_admin():
        return jsonify({"error": "forbidden"}), 403
    payload = request.get_json(force=True) or {}
    id_ = payload.get("id")
    if not id_:
        return jsonify({"error": "missing id"}), 400
    o = CollectItem.query.get(id_)
    if not o:
        return jsonify({"error": "not found"}), 404
    for field in ["title", "summary", "cover_url", "source"]:
        if field in payload:
            setattr(o, field, payload[field])
    if "deep_collected" in payload:
        o.deep_collected = bool(payload["deep_collected"])
    if "deep_data" in payload and payload["deep_data"] is not None:
        o.deep_data = json.dumps(payload["deep_data"], ensure_ascii=False) if not isinstance(payload["deep_data"], str) else payload["deep_data"]
    db.session.commit()
    return jsonify({"ok": True})


@bp.post("/warehouse/delete")
@login_required
def warehouse_delete():
    if not is_admin():
        return jsonify({"error": "forbidden"}), 403
    payload = request.get_json(force=True) or {}
    id_ = payload.get("id")
    if not id_:
        return jsonify({"error": "missing id"}), 400
    o = CollectItem.query.get(id_)
    if not o:
        return jsonify({"error": "not found"}), 404
    db.session.delete(o)
    db.session.commit()
    return jsonify({"ok": True})


@bp.post("/warehouse/analyze")
@login_required
def warehouse_analyze():
    payload = request.get_json(force=True) or {}
    id_ = payload.get("id")
    return jsonify({"ok": True, "message": "AI 分析接口占位", "id": id_})


def _match_rule_for_item(item: CollectItem) -> CollectRule | None:
    try:
        # 优先用原文域名匹配
        from urllib.parse import urlparse
        dom = urlparse(item.original_url or "").netloc
        if dom:
            r = CollectRule.query.filter(CollectRule.enabled.is_(True)).filter(CollectRule.domain.ilike(f"%{dom}%")).first()
            if r:
                return r
        # 其次用来源名称匹配站点
        src = (item.source or "").strip()
        if src:
            r = CollectRule.query.filter(CollectRule.enabled.is_(True)).filter(CollectRule.site_name.ilike(f"%{src}%")).first()
            if r:
                return r
    except Exception:
        pass
    return None


def _simple_xpath_select(soup: BeautifulSoup, xpath: str) -> list:
    xp = (xpath or "").strip()
    if not xp:
        return []
    # 支持形如 //h1 | //article//p | //meta[@property='og:title']/@content
    parts = [p.strip() for p in xp.split("|") if p.strip()]
    results = []
    for p in parts:
        try:
            # 属性选择处理
            attr_match = None
            import re
            m = re.search(r"//meta\[@([^=]+)='([^']+)'\]/@([\w-]+)", p)
            if m:
                key, val, attr = m.group(1), m.group(2), m.group(3)
                for el in soup.select(f"meta[{key}='{val}']"):
                    v = el.get(attr)
                    if v:
                        results.append(v)
                continue
            # tag 路径转 CSS 选择器（非常简化）
            css = " ".join([seg for seg in p.split("//") if seg])
            css = css.replace("/", " ")
            if css:
                results.extend(soup.select(css))
        except Exception:
            continue
    return results


def _extract_with_rule(url: str, rule: CollectRule, headers: dict | None) -> dict:
    r = requests.get(url, timeout=10, headers=headers or None)
    soup = BeautifulSoup(r.text, "html.parser")
    title_val = None
    content_val = None
    # 标题
    for node in _simple_xpath_select(soup, rule.title_xpath or ""):
        if isinstance(node, str):
            title_val = node.strip()
            break
        txt = getattr(node, 'get_text', None)
        if txt:
            title_val = node.get_text(" ", strip=True)
            break
    # 内容
    for node in _simple_xpath_select(soup, rule.content_xpath or ""):
        if isinstance(node, str):
            content_val = node.strip()
            break
        txt = getattr(node, 'get_text', None)
        if txt:
            content_val = node.get_text("\n", strip=True)
            break
    # 回退策略
    updated = False
    if not title_val:
        tnode = soup.select_one("h1") or soup.select_one(".title, .news-title, .article-title")
        if tnode:
            title_val = tnode.get_text(" ", strip=True)
            if not rule.title_xpath:
                rule.title_xpath = "//h1"
                updated = True
    if not content_val:
        cnode = soup.select_one("article") or soup.select_one(".article, .content, .xinhua-content")
        if cnode:
            content_val = cnode.get_text("\n", strip=True)
            if not rule.content_xpath:
                rule.content_xpath = "//article"
                updated = True
    if updated:
        db.session.commit()
    return {"title": title_val or "", "content": content_val or ""}


@bp.post("/warehouse/deep_collect")
@login_required
def warehouse_deep_collect():
    if not is_admin():
        return jsonify({"error": "forbidden"}), 403
    payload = request.get_json(force=True) or {}
    ids = payload.get("ids") or ([] if payload.get("id") is None else [payload.get("id")])
    if not ids:
        return jsonify({"error": "missing ids"}), 400
    updated_ids = []
    for id_ in ids:
        it: CollectItem = CollectItem.query.get(id_)
        if not it or not it.original_url:
            continue
        rule = _match_rule_for_item(it)
        headers = None
        if rule and rule.headers:
            try:
                headers = json.loads(rule.headers)
            except Exception:
                headers = _normalize_headers_text(rule.headers)
        data = None
        try:
            if rule:
                data = _extract_with_rule(it.original_url, rule, headers)
            else:
                r = requests.get(it.original_url, timeout=10, headers=headers or None)
                soup = BeautifulSoup(r.text, "html.parser")
                t = soup.select_one("h1")
                c = soup.select_one("article") or soup.select_one(".article, .content, .xinhua-content")
                data = {"title": t.get_text(" ", strip=True) if t else it.title or "", "content": c.get_text("\n", strip=True) if c else (it.summary or "")}
        except Exception:
            data = {"title": it.title or "", "content": it.summary or ""}
        it.deep_collected = True
        it.deep_data = json.dumps(data, ensure_ascii=False)
        det = CollectDetail.query.filter_by(collect_item_id=it.id).first()
        if not det:
            det = CollectDetail(collect_item_id=it.id)
            db.session.add(det)
        det.title = data.get("title") or (it.title or "")
        det.content = data.get("content") or (it.summary or "")
        db.session.commit()
        updated_ids.append(it.id)
    return jsonify({"ok": True, "updated": updated_ids})


@bp.get("/warehouse/preview/<int:item_id>")
@login_required
def warehouse_preview(item_id: int):
    if not is_admin():
        return jsonify({"error": "forbidden"}), 403
    it = CollectItem.query.get_or_404(item_id)
    det = CollectDetail.query.filter_by(collect_item_id=it.id).first()
    if not det:
        return jsonify({"collected": False, "title": it.title or "", "content": it.summary or ""})
    return jsonify({"collected": True, "title": det.title or "", "content": det.content or ""})


@bp.route("/collect/save", methods=["POST"], strict_slashes=False)
@login_required
def collect_save():
    payload = request.get_json(force=True) or {}
    items = payload.get("items", [])
    keyword = payload.get("keyword", "")
    saved_ids = []
    for it in items:
        obj = CollectItem(
            keyword=keyword,
            title=it.get("标题"),
            summary=it.get("概要"),
            cover_url=it.get("封面"),
            source=it.get("来源"),
            original_url=it.get("原始URL"),
            deep_collected=bool(it.get("深度采集", False)),
            deep_data=json.dumps(it.get("深度数据", {}), ensure_ascii=False),
            saved=True,
        )
        db.session.add(obj)
        db.session.flush()
        saved_ids.append(obj.id)
    db.session.commit()
    return jsonify({"saved": saved_ids})


@bp.route("/collect/deep", methods=["POST"], strict_slashes=False)
@login_required
def collect_deep():
    payload = request.get_json(force=True) or {}
    url = payload.get("url")
    try:
        hdrs = None
        try:
            from urllib.parse import urlparse
            dom = urlparse(url).netloc
            rule = CollectRule.query.filter(CollectRule.enabled.is_(True)).filter(CollectRule.domain.ilike(f"%{dom}%")).first()
            if rule and rule.headers:
                try:
                    hdrs = json.loads(rule.headers)
                except Exception:
                    hdrs = {}
                    for line in rule.headers.splitlines():
                        if ":" in line:
                            k, v = line.split(":", 1)
                            hdrs[k.strip()] = v.strip()
        except Exception:
            hdrs = None
        r = requests.get(url, timeout=10, headers=hdrs or None)
        soup = BeautifulSoup(r.text, "html.parser")
        text = soup.get_text(" ", strip=True)
        data = {"content_summary": text[:1000]}
        return jsonify({"deep_data": data})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@bp.route("/collect/save_deep", methods=["POST"], strict_slashes=False)
@login_required
def collect_save_deep():
    payload = request.get_json(force=True) or {}
    keyword = payload.get("keyword", "")
    deep_data = payload.get("deep_data", {})
    item = payload.get("item", {})
    original_url = item.get("原始URL") or payload.get("original_url")
    if not original_url:
        return jsonify({"error": "missing original_url"}), 400
    obj = CollectItem.query.filter_by(original_url=original_url).first()
    if not obj:
        obj = CollectItem(
            keyword=keyword,
            title=item.get("标题"),
            summary=item.get("概要"),
            cover_url=item.get("封面"),
            source=item.get("来源"),
            original_url=original_url,
            saved=True,
        )
        db.session.add(obj)
    obj.deep_collected = True
    obj.deep_data = json.dumps(deep_data, ensure_ascii=False)
    db.session.commit()
    return jsonify({"id": obj.id, "saved": True})


 


 


 


 


 
@bp.route("/rules", methods=["GET"], strict_slashes=False)
@login_required
def rules_page():
    if not is_admin():
        return redirect(url_for("main.index"))
    try:
        db.create_all()
    except Exception:
        pass
    return render_template("admin/rules.html")


@bp.route("/aiengines", methods=["GET"], strict_slashes=False)
@login_required
def aiengines_page():
    if not is_admin():
        return redirect(url_for("main.index"))
    try:
        db.create_all()
    except Exception:
        pass
    return render_template("admin/aiengines.html")


@bp.get("/aiengines/list")
@login_required
def aiengines_list():
    if not is_admin():
        return jsonify({"items": [], "total": 0})
    kw = request.args.get("keyword", "").strip()
    page = request.args.get("page", type=int) or 1
    size = request.args.get("size", type=int) or 12
    q = AiEngine.query
    if kw:
        like = f"%{kw}%"
        q = q.filter(db.or_(AiEngine.provider.ilike(like), AiEngine.model_name.ilike(like)))
    total = q.count()
    items = q.order_by(AiEngine.updated_at.desc()).offset((page-1)*size).limit(size).all()
    data = []
    for it in items:
        masked = (it.api_key[:3] + "***" + it.api_key[-4:]) if it.api_key else ""
        data.append({
            "id": it.id,
            "provider": it.provider,
            "api_url": it.api_url,
            "api_key_mask": masked,
            "model_name": it.model_name,
            "description": it.description or "",
            "enabled": bool(it.enabled),
            "updated_at": it.updated_at.strftime("%Y-%m-%d %H:%M") if it.updated_at else "",
        })
    return jsonify({"items": data, "total": total, "page": page, "size": size})


@bp.post("/aiengines/save")
@login_required
def aiengines_save():
    if not is_admin():
        return jsonify({"error": "forbidden"}), 403
    p = request.get_json(force=True) or {}
    id_ = p.get("id")
    if id_:
        it = AiEngine.query.get(id_)
        if not it:
            return jsonify({"error": "not found"}), 404
    else:
        it = AiEngine(provider=p.get("provider", ""), api_url=p.get("api_url", ""), api_key=p.get("api_key", ""), model_name=p.get("model_name", ""))
        db.session.add(it)
    it.provider = p.get("provider", it.provider)
    it.api_url = p.get("api_url", it.api_url)
    if p.get("api_key") is not None:
        it.api_key = p.get("api_key")
    it.model_name = p.get("model_name", it.model_name)
    it.description = p.get("description", it.description)
    if "enabled" in p:
        it.enabled = bool(p.get("enabled"))
    db.session.commit()
    return jsonify({"ok": True, "id": it.id})


@bp.post("/aiengines/delete")
@login_required
def aiengines_delete():
    if not is_admin():
        return jsonify({"error": "forbidden"}), 403
    p = request.get_json(force=True) or {}
    id_ = p.get("id")
    if not id_:
        return jsonify({"error": "missing id"}), 400
    it = AiEngine.query.get(id_)
    if not it:
        return jsonify({"error": "not found"}), 404
    db.session.delete(it)
    db.session.commit()
    return jsonify({"ok": True})


@bp.get("/rules/list")
@login_required
def rules_list():
    if not is_admin():
        return jsonify({"items": [], "total": 0})
    kw = request.args.get("keyword", "").strip()
    page = request.args.get("page", type=int) or 1
    size = request.args.get("size", type=int) or 10
    q = CollectRule.query
    if kw:
        like = f"%{kw}%"
        q = q.filter(db.or_(CollectRule.site_name.ilike(like), CollectRule.domain.ilike(like)))
    total = q.count()
    items = q.order_by(CollectRule.updated_at.desc()).offset((page-1)*size).limit(size).all()
    data = []
    for it in items:
        data.append({
            "id": it.id,
            "site_name": it.site_name,
            "domain": it.domain,
            "title_xpath": it.title_xpath or "",
            "content_xpath": it.content_xpath or "",
            "headers": it.headers or "",
            "enabled": bool(it.enabled),
            "updated_at": it.updated_at.strftime("%Y-%m-%d %H:%M") if it.updated_at else "",
        })
    return jsonify({"items": data, "total": total, "page": page, "size": size})


@bp.post("/rules/save")
@login_required
def rules_save():
    if not is_admin():
        return jsonify({"error": "forbidden"}), 403
    p = request.get_json(force=True) or {}
    id_ = p.get("id")
    if id_:
        it = CollectRule.query.get(id_)
        if not it:
            return jsonify({"error": "not found"}), 404
    else:
        it = CollectRule(site_name=p.get("site_name", ""), domain=p.get("domain", ""))
        db.session.add(it)
    it.site_name = p.get("site_name", it.site_name)
    it.domain = p.get("domain", it.domain)
    it.title_xpath = p.get("title_xpath", it.title_xpath)
    it.content_xpath = p.get("content_xpath", it.content_xpath)
    raw_hdr = p.get("headers")
    norm = _normalize_headers_text(raw_hdr)
    if norm is not None:
        it.headers = json.dumps(norm, ensure_ascii=False)
    elif raw_hdr is not None:
        it.headers = raw_hdr
    if "enabled" in p:
        it.enabled = bool(p.get("enabled"))
    db.session.commit()
    return jsonify({"ok": True, "id": it.id})


@bp.post("/rules/delete")
@login_required
def rules_delete():
    if not is_admin():
        return jsonify({"error": "forbidden"}), 403
    p = request.get_json(force=True) or {}
    id_ = p.get("id")
    if not id_:
        return jsonify({"error": "missing id"}), 400
    it = CollectRule.query.get(id_)
    if not it:
        return jsonify({"error": "not found"}), 404
    db.session.delete(it)
    db.session.commit()
    return jsonify({"ok": True})
def _normalize_headers_text(raw: str | None) -> dict | None:
    if not raw:
        return None
    try:
        return json.loads(raw)
    except Exception:
        pass
    headers: dict = {}
    for line in (raw or "").splitlines():
        line = line.strip()
        if not line:
            continue
        # 处理可能的反引号包裹
        if line.startswith("`") and line.endswith("`"):
            line = line[1:-1]
        # 兼容冒号换行的格式，例如："Accept:" 后面在下一行
        if line.endswith(":"):
            key = line[:-1].strip()
            headers[key] = ""
            continue
        if ":" in line:
            k, v = line.split(":", 1)
            k = k.strip()
            v = v.strip().strip("\"").strip("`")
            # 多行聚合，例如前一行只有 key:
            if k in headers and headers[k] == "":
                headers[k] = v
            else:
                headers[k] = v
        else:
            # 作为上一键的延续（很少见）
            if headers:
                last_key = list(headers.keys())[-1]
                headers[last_key] = (headers[last_key] + " " + line).strip()
    return headers or None
