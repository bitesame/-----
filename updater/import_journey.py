#!/usr/bin/env python3
"""journey.927927927.xyz (교주의 여정) 스튜디오에 있고 우리 사이트에 없는 Spine 모델을 가져와 extra/ 에 추가.

- 목록: https://journey.927927927.xyz/spine-manifest.json
- 파일: https://assets.927927927.xyz/spine/<folderName>/<파일>
- 우리 쪽에 '볼 수 없음'으로 있던 모델은 같은 자리(cat/name)에 넣어 교체
- 그쪽 서버가 요청이 많으면 429 를 주므로 하나씩 천천히 받음 (중간에 멈춰도 다시 실행하면 이어서 받음)
- 받지 못한 모델은 '볼 수 없음' + 이유로 목록에 남김

사용: python updater/import_journey.py   (DRY_RUN=1 이면 목록만)
"""
import gzip, hashlib, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import update_from_viewer as U  # lossless_webp, SITE, NAMES, SITE_BASE 재사용

LIST = "https://journey.927927927.xyz/spine-manifest.json"
FILES = "https://assets.927927927.xyz/spine/"
LOC = "https://journey.927927927.xyz/locales/ko-KR/"
UA = {"User-Agent": "Mozilla/5.0 (TrickcalSpineSite importer)", "Referer": "https://journey.927927927.xyz/"}
SITE = U.SITE
GAP = float(os.environ.get("GAP", "0.6"))   # 요청 사이 쉬는 시간(초)


def log(*a):
    print(*a, flush=True)


def get(url, tries=10):
    wait = 20
    for i in range(tries):
        time.sleep(GAP)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=180) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (429, 503) and i < tries - 1:
                ra = e.headers.get("Retry-After")
                w = int(ra) if ra and ra.isdigit() else wait
                log("    서버가 잠시 쉬라고 함(%d) → %d초 대기" % (e.code, w))
                time.sleep(w); wait = min(wait * 2, 300)
                continue
            raise
        except Exception:
            if i == tries - 1:
                raise
            time.sleep(5 * (i + 1))


# ------------------------------------------------------------------ 분류
SUBS = [("活动大厅", "이벤트 로비"), ("活动高光", "이벤트 하이라이트"), ("活动CG", "이벤트 CG"), ("活动组件", "이벤트 부품"),
        ("祭坛", "제단"), ("通行证边框", "패스 테두리"), ("动态头像", "동적 프로필"), ("召唤物", "소환물"), ("名牌", "명찰"),
        ("装饰徽章", "장식 배지"), ("主线章节", "메인 챕터"), ("迷你游戏", "미니게임")]


def placement(e, stem):
    rc = e["resourceCategory"]
    if rc == "正常使徒":
        return "apostle", "standing/" + stem, ""
    if rc == "战斗模型":
        return "battle", "ingame/hero/" + stem, ""
    if rc.startswith("aside"):
        return "aside", "outgame/aside/" + stem, ""
    if rc == "宠物":
        return "pet", "outgame/pet/" + stem, ""
    if rc == "NPC":
        return "npc", "standing/" + stem, ""
    if rc == "怪物":
        return "monster", "ingame/monster/" + stem, ""
    if rc == "其余/家具":
        return "furniture", "outgame/collections/" + stem, ""
    sub = next((k for z, k in SUBS if z in rc), "기타")
    if "国际服" in rc:
        sub += " / 글로벌"
    elif "韩服" in rc:
        sub += " / 한국"
    return "other", "outgame/journey/" + stem, sub


def char_name(base):
    return U.NAMES.get("characters", {}).get(base.lower())


def make_label(e, stem, group, skin_names, aside_names):
    base = e["baseFileName"]
    named = U.NAMES.get("names", {}).get(stem)
    if named:
        return named, {}
    m = re.fullmatch(r"([A-Za-z0-9]+?)_?Skin(\d+)", base)
    if group in ("apostle", "battle"):
        c = (m.group(1) if m else base).lower()
        cname = char_name(c) or (m.group(1) if m else base)
        if m:
            n = int(m.group(2))
            sk = (U.NAMES.get("skins", {}).get(c, {}) or {}).get("Skin%d" % n) or (skin_names.get(c) or {}).get("Skin%d" % n) or "스킨 %d" % n
            return "%s (%s)" % (sk, cname), dict(char=c, skinNo=n, skin=sk, charLabel=cname)
        return cname, dict(char=c, skinNo=0, skin="기본", charLabel=cname)
    if group == "aside":
        owner = stem[:-5] if stem.endswith("aside") else stem
        an = aside_names.get(stem) or aside_names.get(owner)
        on = char_name(owner) or owner
        return ("%s (%s)" % (an, on) if an else "%s 어사이드" % on), {}
    rules = [(r"UserAniProfileSpine(\d+)", "동적 프로필 {0}"), (r"NamePlateSpineGlobal(\d+)", "명찰 글로벌 {0}"),
             (r"SkinPassBorderline_(\d+)", "패스 테두리 {0}"), (r"DecoBadgeSpine_?(\w*)", "장식 배지 {0}")]
    for rx, fmt in rules:
        mm = re.fullmatch(rx, base)
        if mm:
            return fmt.format(*mm.groups()).strip(), {}
    mm = re.fullmatch(r"MyHomeLobby_Altar_?(\w*)", base)
    if mm:
        who = mm.group(1)
        return ("%s 제단" % (char_name(who.lower()) or who) if who else "제단"), {}
    return re.sub(r"_+", " ", base), {}


# ------------------------------------------------------------------ 받아서 변환
def from_disk(meta, now):
    """이미 받아 둔 파일이 있으면 다시 받지 않고 목록 항목만 만듦."""
    stem = meta["name"]
    d = os.path.join(SITE, "assets", "spine", *meta["cat"].split("/"), stem)
    a, g = os.path.join(d, stem + ".atlas"), os.path.join(d, stem + ".skel.gz")
    if not (os.path.exists(a) and os.path.exists(g)):
        return None
    skel = gzip.decompress(open(g, "rb").read())
    pages = [x.group(1) for x in U.PAGE_RE.finditer(open(a, encoding="utf-8").read())]
    wl = [p for p in pages if os.path.exists(os.path.join(d, p[:-4] + ".ll.webp"))]
    if not pages or any(p not in wl and not os.path.exists(os.path.join(d, p)) for p in pages):
        return None
    sig = hashlib.md5(skel).hexdigest()[:10]
    out = dict(meta)
    out.update({"version": skel[9:9 + skel[8] - 1].decode("ascii", "replace"), "pngs": pages, "missing": [], "sig": sig,
                "gz": True, "thumb": False, "added": now, "v": "%s-%x" % (sig, now), "source": "journey.927927927.xyz"})
    out.pop("unavailable", None); out.pop("reason", None)
    if wl:
        out["wl"] = wl
    return out


def import_one(e, meta, now):
    local = from_disk(meta, now)
    if local:
        return local
    stem = meta["name"]
    fold = e["folderName"] + "/"
    skel = get(FILES + urllib.parse.quote(fold + e["skeletonFileName"]))
    atlas_b = get(FILES + urllib.parse.quote(fold + e["atlasFileName"]))
    if not skel or not atlas_b:
        raise RuntimeError("파일 없음")
    if e.get("skeletonFormat", "binary") != "binary":
        raise RuntimeError("json 형식 skel")
    ver = skel[9:9 + skel[8] - 1].decode("ascii", "replace") if len(skel) > 9 else "?"
    if not ver.startswith("4.1"):
        raise RuntimeError("Spine %s (4.1 아님)" % ver)
    atlas = atlas_b.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    atlas = U.PAGE_RE.sub(lambda x: x.group(1), atlas)
    pages = [x.group(1) for x in U.PAGE_RE.finditer(atlas)]
    if not pages:
        raise RuntimeError("atlas 페이지 없음")
    d = os.path.join(SITE, "assets", "spine", *meta["cat"].split("/"), stem)
    os.makedirs(d, exist_ok=True)
    texfiles = {t.lower(): t for t in e["textureFileNames"]}
    texdata = {}
    for p in pages:
        src = texfiles.get(p.lower(), p)
        data = get(FILES + urllib.parse.quote(fold + src))
        if not data:
            raise RuntimeError("텍스처 없음: " + p)
        texdata[p] = data
    open(os.path.join(d, stem + ".atlas"), "w", encoding="utf-8", newline="\n").write(atlas)
    gz = gzip.compress(skel, compresslevel=9, mtime=0)
    assert gzip.decompress(gz) == skel
    open(os.path.join(d, stem + ".skel.gz"), "wb").write(gz)
    wl = []
    for p, data in texdata.items():
        w = U.lossless_webp(data)
        if w:
            open(os.path.join(d, p[:-4] + ".ll.webp"), "wb").write(w); wl.append(p)
        else:
            open(os.path.join(d, p), "wb").write(data)
    sig = hashlib.md5(skel).hexdigest()[:10]
    out = dict(meta)
    out.update({"version": ver, "pngs": pages, "missing": [], "sig": sig, "gz": True, "thumb": False,
                "added": now, "v": "%s-%x" % (sig, now), "source": "journey.927927927.xyz"})
    out.pop("unavailable", None); out.pop("reason", None)
    if wl:
        out["wl"] = wl
    return out


def main():
    jl = json.loads(get(LIST).decode("utf-8"))["entries"]
    skin_names = json.loads((get(LOC + "character-skin-names.json") or b"{}").decode("utf-8"))
    aside_names = json.loads((get(LOC + "aside-names.json") or b"{}").decode("utf-8"))
    man = json.loads(U.get(U.SITE_BASE + "manifest.json?t=%d" % time.time()).decode("utf-8"))["items"]
    xpath = os.path.join(SITE, "manifest.json")
    extra = json.load(open(xpath, encoding="utf-8")) if os.path.exists(xpath) else {"items": []}
    xitems = extra["items"]
    allitems = [i for i in man + xitems if i["group"] != "background"]
    ok = {i["name"].lower() for i in allitems if not i.get("unavailable")}
    na = {}
    for i in allitems:
        if i.get("unavailable"):
            na.setdefault(i["name"].lower(), i)
    todo, seen = [], set()
    for e in jl:
        stem = e["baseFileName"].lower()
        if not e.get("isComplete") or stem in ok or stem in seen:
            continue
        seen.add(stem)
        if stem in na:      # 우리 쪽 '볼 수 없음' 자리에 그대로 넣음
            old = na[stem]
            meta = {k: old[k] for k in ("cat", "name", "group", "sub", "label", "char", "skinNo", "skin", "charLabel") if k in old}
        else:
            group, cat, sub = placement(e, stem)
            label, extra_meta = make_label(e, stem, group, skin_names, aside_names)
            meta = dict(cat=cat, name=stem, group=group, sub=sub, label=label, **extra_meta)
        todo.append((e, meta))
    log("가져올 모델 %d개 (그중 우리 쪽 '볼 수 없음' 교체 %d개)" % (len(todo), sum(m["name"] in na for _, m in todo)))
    if os.environ.get("DRY_RUN"):
        for e, m in todo:
            log("  [dry] %-9s %-28s %s | %s" % (m["group"], m.get("sub", ""), m["label"], m["cat"]))
        return
    now = int(time.time())
    added, failed = 0, []

    def save():
        extra["generated"] = int(time.time())
        extra["count"] = len(xitems)
        extra["version"] = hashlib.md5(json.dumps([(i["cat"], i["name"], i.get("sig", "")) for i in xitems]).encode()).hexdigest()[:12]
        os.makedirs(SITE, exist_ok=True)
        json.dump(extra, open(xpath, "w", encoding="utf-8"), ensure_ascii=False, indent=0)

    for n, (e, m) in enumerate(todo, 1):
        key = (m["cat"], m["name"])
        try:
            it = import_one(e, m, now)
            added += 1
            log("  [%d/%d] + %s (%s)" % (n, len(todo), it["label"], it["cat"]))
        except Exception as ex:
            failed.append("%s: %s" % (m["name"], ex))
            it = dict(m, pngs=[], missing=[], unavailable=True, reason="받기 실패: %s" % ex, added=now)
            log("  [%d/%d] x %s — %s" % (n, len(todo), m["label"], ex))
        xitems[:] = [x for x in xitems if (x["cat"], x["name"]) != key] + [it]
        if n % 10 == 0:
            save()
    save()
    log("완료: 추가 %d, 실패 %d %s" % (added, len(failed), failed[:20]))


if __name__ == "__main__":
    main()
