#!/usr/bin/env python3
"""GitHub Actions 에서 실행: trickcalrevive-viewer 에 새 모델이 올라오면 받아서 우리 사이트(Cloudflare Pages)에 추가.

1) 뷰어의 characters.json 버전이 바뀌었는지 확인 (안 바뀌었으면 끝)
2) 우리 사이트의 현재 파일들을 site/ 에 준비 (Actions 캐시 → 없으면 우리 Cloudflare 에서 내려받기)
3) 뷰어에만 있는 모델(또는 우리 쪽에서 '볼 수 없음'인 모델)을 받아
   - skel → skel.gz (풀었을 때 바이트 동일 확인), 텍스처 → 무손실 WebP (픽셀 동일 확인, 더 작을 때만)
   - 썸네일은 뷰어의 초상 이미지를 줄여서 사용
4) manifest.json 갱신 후 wrangler 로 Cloudflare Pages 에 배포 (바뀐 파일만 올라감)

환경변수: CLOUDFLARE_API_TOKEN, CLOUDFLARE_ACCOUNT_ID (GitHub 저장소 Secrets)
옵션: FORCE=1 이면 버전이 같아도 검사
필요한 Cloudflare 토큰 권한: "Edit Cloudflare Workers" 템플릿 (Account / Cloudflare Pages / Edit 포함)
토큰이 틀리면 실행 결과의 "Cloudflare 토큰 점검" 메모에 이유가 나옴
"""
import gzip, hashlib, io, json, os, re, subprocess, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

SITE_BASE = os.environ.get("SITE_BASE", "https://trickcal-spine-studio.pages.dev/")
VIEWER = os.environ.get("VIEWER", "https://trickcalrevive-viewer.pages.dev/")
CDN = os.environ.get("VIEWER_CDN", "https://cdn.trickcalreviveviewer.site/")
PROJECT = os.environ.get("CF_PROJECT", "trickcal-spine-studio")
GH_PAGES = os.environ.get("GH_PAGES", "https://bitesame.github.io/-----/")
HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "state.json")
SITE = os.path.abspath(os.environ.get("SITE_DIR", "site"))
UA = {"User-Agent": "Mozilla/5.0 (TrickcalSpineSite updater; github actions)"}
PAGE_RE = re.compile(r"^(\S+?\.png)(\?v=\S*)?$", re.I | re.M)


def log(*a):
    print(*a, flush=True)


def get(url, tries=3):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if i == tries - 1:
                raise
        except Exception:
            if i == tries - 1:
                raise
        time.sleep(2 * (i + 1))


q = lambda p: "/".join(urllib.parse.quote(x) for x in p.split("/"))


# ------------------------------------------------------------------ 우리 사이트 파일 준비
def derived_paths(items):
    """manifest 로부터 사이트에 있어야 할 파일 목록 (썸네일은 없을 수도 있음 → optional)."""
    need, optional = set(), set()
    for it in items:
        if it.get("unavailable"):
            continue
        if it["group"] == "background":
            need.add("assets/bg/%s/%s" % (it["cat"], it["pngs"][0]))
            optional.add("assets/thumbs/%s/%s.webp" % (it["cat"], it["name"]))
        else:
            b = "assets/spine/%s/%s/" % (it["cat"], it["name"])
            need.add(b + it["name"] + ".atlas")
            need.add(b + it["name"] + (".skel.gz" if it.get("gz") else ".skel"))
            for p in it["pngs"]:
                need.add(b + (p[:-4] + ".ll.webp" if p in (it.get("wl") or []) else p))
            optional.add("assets/thumbs/spine/%s/%s.png" % (it["cat"], it["name"]))
    return need, optional - need


def ensure_site(items):
    need, optional = derived_paths(items)
    todo = [(p, True) for p in need if not os.path.exists(os.path.join(SITE, p))] + \
           [(p, False) for p in optional if not os.path.exists(os.path.join(SITE, p))]
    log("사이트 파일: 필요 %d, 썸네일 %d, 캐시에 없어 받을 것 %d" % (len(need), len(optional), len(todo)))
    missing = []

    def one(job):
        p, required = job
        data = get(SITE_BASE + q(p))
        if data is None:
            if required:
                missing.append(p)
            return
        out = os.path.join(SITE, p)
        os.makedirs(os.path.dirname(out), exist_ok=True)
        open(out, "wb").write(data)

    with ThreadPoolExecutor(24) as ex:
        list(ex.map(one, todo))
    if len(missing) > max(5, len(need) * 0.01):
        raise RuntimeError("우리 사이트에서 받지 못한 파일이 너무 많음 (%d개) — 배포 중단" % len(missing))
    if missing:
        log("주의: 받지 못한 파일 %d개: %s" % (len(missing), missing[:5]))


# ------------------------------------------------------------------ 새 모델 찾기
def kind_of_cat(cat):
    if cat.startswith("standing/"):
        return "st"
    if cat.startswith("ingame/hero/"):
        return "bt"
    if cat.startswith("outgame/aside/"):
        return "as"
    if cat.startswith("outgame/pet/") or cat.startswith("minimi"):
        return "pet"
    return "ot"


NAMES = json.load(open(os.path.join(HERE, "names.json"), encoding="utf-8")) if os.path.exists(os.path.join(HERE, "names.json")) else {}


def ko(names_obj, fallback):
    """뷰어의 한국어 이름. 번역 안 된 '(EN) …' 은 쓰지 않음."""
    v = (names_obj or {}).get("ko")
    if v and not v.startswith("(EN)"):
        return v
    return fallback


def viewer_models(chars):
    """뷰어 목록 → (kind, stem, 우리 cat, group, sub, label, char, skinNo, skinLabel, charLabel, path, fn, portrait)"""
    out = []
    for c in chars:
        cat_kind = c.get("category") or "apostle"
        base0 = (c.get("skins") or [{}])[0].get("skelFile", "")[:-5].lower()
        cname = NAMES.get("characters", {}).get(base0) or ko(c.get("names"), c.get("name"))
        for s in c.get("skins", []):
            sid = s.get("id", "base")
            stem = s["skelFile"][:-5].lower()
            portrait = s.get("portrait") or c.get("portrait")
            m = re.fullmatch(r"skin(\d+)", sid)
            skin_no = int(m.group(1)) if m else 0
            sname = NAMES.get("skins", {}).get(base0, {}).get("Skin%d" % skin_no) or NAMES.get("names", {}).get(stem) \
                or ko(s.get("names"), s.get("name"))
            skin_label = sname if skin_no else "기본"
            if cat_kind == "apostle":
                base_stem = (c.get("skins")[0]["skelFile"][:-5]).lower()
                lab = cname if not skin_no else "%s (%s)" % (skin_label, cname)
                out.append(dict(kind="st", stem=stem, cat="standing/" + stem, group="apostle", sub="", label=lab, char=base_stem,
                                skinNo=skin_no, skin=skin_label, charLabel=cname, path=s["path"], fn=s["skelFile"][:-5],
                                atlas=s["atlasFile"], portrait=portrait))
                bm = s.get("battleModel")
                if bm:
                    out.append(dict(kind="bt", stem=bm["skelFile"][:-5].lower(), cat="ingame/hero/" + bm["skelFile"][:-5].lower(),
                                    group="battle", sub="", label=lab, char=base_stem, skinNo=skin_no, skin=skin_label, charLabel=cname,
                                    path=bm["path"], fn=bm["skelFile"][:-5], atlas=bm["atlasFile"], portrait=portrait))
            else:
                if stem.endswith("aside"):
                    cat_kind = "yearning"          # 뷰어가 다른 분류에 넣은 어사이드도 어사이드로
                group, kind, prefix = {"yearning": ("aside", "as", "outgame/aside/"), "pet": ("pet", "pet", "outgame/pet/"),
                                       "npc": ("npc", "st", "standing/")}.get(cat_kind, ("other", "ot", "outgame/viewer/"))
                cname = NAMES.get("names", {}).get(stem) or cname
                lab = cname if len(c.get("skins", [])) == 1 or not skin_no else "%s (%s)" % (sname, cname)
                if group == "aside" and cname:
                    owner = c["id"].replace("aside_", "")
                    lab = "%s (%s)" % (cname, owner) if owner else cname
                out.append(dict(kind=kind, stem=stem, cat=prefix + stem, group=group, sub="" if group != "other" else "새로 추가됨",
                                label=lab, path=s["path"], fn=s["skelFile"][:-5], atlas=s["atlasFile"], portrait=portrait))
    return out


# ------------------------------------------------------------------ 받아서 변환
def lossless_webp(png_bytes):
    from PIL import Image
    im = Image.open(io.BytesIO(png_bytes)); im.load()
    b = io.BytesIO()
    im.save(b, "WEBP", lossless=True, exact=True, quality=50, method=4)
    ok = Image.open(io.BytesIO(b.getvalue())).convert("RGBA").tobytes() == im.convert("RGBA").tobytes()
    return b.getvalue() if ok and b.tell() < len(png_bytes) else None


def thumb_png(img_bytes):
    from PIL import Image
    im = Image.open(io.BytesIO(img_bytes)).convert("RGBA")
    im.thumbnail((160, 160))
    canvas = Image.new("RGBA", (160, 160), (0, 0, 0, 0))
    canvas.paste(im, ((160 - im.width) // 2, (160 - im.height) // 2), im)
    b = io.BytesIO(); canvas.save(b, "PNG"); return b.getvalue()


def import_model(m, now):
    base = m["path"]
    skel = get(CDN + q(base + "/" + m["fn"] + ".skel"))
    atlas_b = get(CDN + q(base + "/" + m["atlas"]))
    if not skel or not atlas_b:
        raise RuntimeError("파일 없음")
    ver = skel[9:9 + skel[8] - 1].decode("ascii", "replace") if len(skel) > 9 else "?"
    if not ver.startswith("4.1"):
        raise RuntimeError("Spine %s" % ver)
    atlas = PAGE_RE.sub(lambda x: x.group(1), atlas_b.decode("utf-8"))
    pages = [x.group(1) for x in PAGE_RE.finditer(atlas)]
    if not pages:
        raise RuntimeError("atlas 페이지 없음")
    d = os.path.join(SITE, "assets", "spine", *m["cat"].split("/"), m["stem"])
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, m["stem"] + ".atlas"), "w", encoding="utf-8", newline="\n").write(atlas)
    gz = gzip.compress(skel, compresslevel=9, mtime=0)
    assert gzip.decompress(gz) == skel
    open(os.path.join(d, m["stem"] + ".skel.gz"), "wb").write(gz)
    wl = []
    for p in pages:
        data = get(CDN + q(base + "/" + p))
        if not data:
            raise RuntimeError("텍스처 없음: " + p)
        w = lossless_webp(data)
        if w:
            open(os.path.join(d, p[:-4] + ".ll.webp"), "wb").write(w); wl.append(p)
        else:
            open(os.path.join(d, p), "wb").write(data)
    thumb = False
    if m.get("portrait"):
        img = get(VIEWER.rstrip("/") + "/" + q(m["portrait"].lstrip("/")))
        if img:
            t = os.path.join(SITE, "assets", "thumbs", "spine", *m["cat"].split("/"), m["stem"] + ".png")
            os.makedirs(os.path.dirname(t), exist_ok=True)
            open(t, "wb").write(thumb_png(img)); thumb = True
    sig = hashlib.md5(skel).hexdigest()[:10]
    e = {"cat": m["cat"], "name": m["stem"], "group": m["group"], "sub": m["sub"], "label": m["label"], "version": ver,
         "pngs": pages, "missing": [], "sig": sig, "gz": True, "thumb": thumb, "added": now,
         "v": "%s-%x" % (sig, now), "source": "trickcalrevive-viewer"}
    if wl:
        e["wl"] = wl
    for k in ("char", "skinNo", "skin", "charLabel"):
        if k in m:
            e[k] = m[k]
    return e


def check_token():
    """토큰이 유효한지, 설정한 계정에 접근 가능한지 Cloudflare 에 물어봄 (토큰 값은 출력하지 않음)."""
    tok = (os.environ.get("CLOUDFLARE_API_TOKEN") or "").strip()
    acc = (os.environ.get("CLOUDFLARE_ACCOUNT_ID") or "").strip()
    os.environ["CLOUDFLARE_API_TOKEN"], os.environ["CLOUDFLARE_ACCOUNT_ID"] = tok, acc
    def api(path):
        req = urllib.request.Request("https://api.cloudflare.com/client/v4" + path, headers={"Authorization": "Bearer " + tok})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            return json.loads(e.read() or b"{}")
    info = []
    info.append("토큰 길이 %d, 계정ID 길이 %d" % (len(tok), len(acc)))
    import string
    ok_chars = set(string.ascii_letters + string.digits + "_-")
    info.append("글자 구성: %s" % ("정상(영문/숫자/_-)" if tok and set(tok) <= ok_chars else "공백이나 다른 문자 포함"))
    v = api("/user/tokens/verify")
    info.append("사용자 토큰 확인: %s" % ((v.get("result") or {}).get("status") or v.get("errors")))
    va = api("/accounts/%s/tokens/verify" % acc)
    info.append("계정 토큰 확인: %s" % ((va.get("result") or {}).get("status") or va.get("errors")))
    a = api("/accounts?per_page=50")
    ids = [x.get("id") for x in (a.get("result") or [])]
    info.append("접근 가능한 계정 %d개, 설정한 계정 포함: %s" % (len(ids), acc in ids))
    p = api("/accounts/%s/pages/projects/%s" % (acc, PROJECT))
    info.append("Pages 프로젝트 조회: %s" % ("성공" if p.get("success") else p.get("errors")))
    print("::notice title=Cloudflare 토큰 점검::" + " / ".join(str(x) for x in info), flush=True)


# ------------------------------------------------------------------ main
def main():
    state = json.load(open(STATE, encoding="utf-8")) if os.path.exists(STATE) else {}
    vj = json.loads(get(VIEWER + "characters.json").decode("utf-8"))
    vver = vj.get("version")
    log("뷰어 목록 버전:", vver, "/ 마지막으로 반영한 버전:", state.get("viewer_version"))
    if vver == state.get("viewer_version") and not os.environ.get("FORCE"):
        log("바뀐 것 없음")
        return
    man = json.loads(get(SITE_BASE + "manifest.json?t=%d" % time.time()).decode("utf-8"))
    items = man["items"]
    have = {}
    for it in items:
        if it["group"] == "background":
            continue
        have[(kind_of_cat(it["cat"]), it["name"])] = it
    names_any = {it["name"] for it in items if it["group"] != "background" and not it.get("unavailable")}
    now = int(time.time())
    new, replaced, failed = [], 0, []
    for m in viewer_models(vj["characters"]):
        cur = have.get((m["kind"], m["stem"]))
        if cur and not cur.get("unavailable"):
            continue
        if m["kind"] == "ot" and m["stem"] in names_any:   # 몬스터 등은 이름으로만 중복 확인
            continue
        new.append((m, cur))
    log("새로 넣을 모델 %d개" % len(new))
    print("::notice title=새 모델::%d개 — %s" % (len(new), ", ".join(m["cat"] for m, _ in new)[:800]), flush=True)
    if os.environ.get("DRY_RUN"):
        for m, cur in new:
            log("  [dry] %s | %s | %s%s" % (m["group"], m["label"], m["cat"], " (볼 수 없음 → 교체)" if cur else ""))
        return
    if not new:
        state["viewer_version"] = vver
        json.dump(state, open(STATE, "w", encoding="utf-8"), indent=1)
        return
    ensure_site(items)
    for m, cur in new:
        try:
            e = import_model(m, now)
            if cur:
                items.remove(cur); replaced += 1
            items.append(e)
            log("  + %s (%s)" % (e["label"], e["cat"]))
        except Exception as ex:
            failed.append("%s: %s" % (m["cat"], ex))
    if failed:
        log("받지 못한 모델 %d개: %s" % (len(failed), failed[:10]))
    man["items"] = items
    man["generated"] = now
    man["count"] = len(items)
    man["version"] = hashlib.md5(json.dumps([(i["cat"], i["name"], i.get("sig", "")) for i in items]).encode()).hexdigest()[:12]
    os.makedirs(SITE, exist_ok=True)
    json.dump(man, open(os.path.join(SITE, "manifest.json"), "w", encoding="utf-8"), ensure_ascii=False)
    open(os.path.join(SITE, "_headers"), "w", encoding="utf-8").write(
        "/*\n  Access-Control-Allow-Origin: *\n/assets/*\n  Cache-Control: public, max-age=604800\n"
        "/assets/*.gz\n  Content-Type: application/octet-stream\n/manifest.json\n  Cache-Control: no-cache\n")
    open(os.path.join(SITE, "_redirects"), "w", encoding="utf-8").write(
        "/ {0} 302\n/index.html {0} 302\n/index {0} 302\n/compose.html {0}compose.html 302\n/compose {0}compose.html 302\n".format(GH_PAGES))
    check_token()
    log("Cloudflare 에 배포 (새로 추가 %d, '볼 수 없음'에서 바뀜 %d)" % (len(new) - len(failed), replaced))
    r = subprocess.run(["npx", "--yes", "wrangler@4", "pages", "deploy", SITE, "--project-name", PROJECT,
                        "--branch", "main", "--commit-dirty=true"], capture_output=True, text=True)
    out = (r.stdout or "") + (r.stderr or "")
    print(out[-4000:], flush=True)
    if r.returncode != 0:
        errs = [l for l in out.splitlines() if "ERROR" in l or "error" in l.lower()][-3:]
        raise RuntimeError("wrangler 배포 실패: " + " | ".join(errs or out.splitlines()[-3:]))
    state["viewer_version"] = vver
    state["last_run"] = time.strftime("%Y-%m-%d %H:%M", time.gmtime())
    state["last_added"] = [e for e in (m["cat"] for m, _ in new)][:50]
    json.dump(state, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    import traceback
    try:
        main()
    except Exception as e:
        # GitHub 의 공개 주석(annotation)으로 이유를 남김 (로그는 로그인해야 보임)
        msg = "%s: %s" % (type(e).__name__, e)
        print("::error title=업데이트 실패::" + " ".join(msg.split())[:900], flush=True)
        traceback.print_exc()
        sys.exit(1)
