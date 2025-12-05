from flask import Blueprint, request, jsonify
from .crawler import search_baidu, fetch_xinhua_sichuan


bp = Blueprint("fetch", __name__)


@bp.get("/search")
def search():
    q = request.args.get("q", "")
    if not q:
        return jsonify({"items": [], "keyword": q})
    items = search_baidu(q)
    return jsonify({"items": items, "keyword": q})


@bp.get("/xinhua")
def xinhua():
    q = request.args.get("q")
    limit = request.args.get("limit", type=int) or 12
    items = fetch_xinhua_sichuan(q, limit=limit)
    return jsonify({"items": items, "keyword": q or ""})
