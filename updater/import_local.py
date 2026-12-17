#!/usr/bin/env python3
"""사용자가 준 Spine 폴더(skel.bytes / atlas.txt / png)를 extra/ 에 넣고 목록에 추가.

사용: python updater/import_local.py <폴더> <cat> <name> <label> [char charLabel skinNo skin]
예:   python updater/import_local.py "C:/Users/PC/Downloads/CrepeTasteful/default" standing/crepetasteful crepetasteful "크레페(맛들림)"
- 우리 목록에 같은 cat/name 이 '볼 수 없음'으로 있으면 그 자리를 교체
"""
import glob, gzip, hashlib, json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import update_from_viewer as U


def main():
    src, cat, name, label = sys.argv[1:5]
    extra_meta = {}
    if len(sys.argv) > 5:
        c, cl, sn, sk = sys.argv[5:9]
        extra_meta = dict(char=c, charLabel=cl, skinNo=int(sn), skin=sk)
    skel_p = glob.glob(os.path.join(src, "*.skel.bytes")) + glob.glob(os.path.join(src, "*.skel"))
    atlas_p = glob.glob(os.path.join(src, "*.atlas.txt")) + glob.glob(os.path.join(src, "*.atlas"))
    skel = open(skel_p[0], "rb").read()
    ver = skel[9:9 + skel[8] - 1].decode("ascii", "replace")
    if not ver.startswith("4.1"):
        raise SystemExit("Spine %s (4.1 아님)" % ver)
    atlas = open(atlas_p[0], encoding="utf-8-sig").read().replace("\r\n", "\n").replace("\r", "\n")
    atlas = U.PAGE_RE.sub(lambda x: x.group(1), atlas)
    pages = [x.group(1) for x in U.PAGE_RE.finditer(atlas)]
    d = os.path.join(U.SITE, "assets", "spine", *cat.split("/"), name)
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, name + ".atlas"), "w", encoding="utf-8", newline="\n").write(atlas)
    gz = gzip.compress(skel, compresslevel=9, mtime=0)
    assert gzip.decompress(gz) == skel
    open(os.path.join(d, name + ".skel.gz"), "wb").write(gz)
    wl = []
    for p in pages:
        data = open(os.path.join(src, p), "rb").read()
        w = U.lossless_webp(data)
        if w:
            open(os.path.join(d, p[:-4] + ".ll.webp"), "wb").write(w); wl.append(p)
        else:
            open(os.path.join(d, p), "wb").write(data)
    now = int(time.time())
    sig = hashlib.md5(skel).hexdigest()[:10]
    man = json.loads(U.get(U.SITE_BASE + "manifest.json?t=%d" % now).decode("utf-8"))["items"]
    old = next((i for i in man if i["cat"] == cat and i["name"] == name), None)
    e = {k: old[k] for k in ("group", "sub", "race", "star", "role", "pos") if old and k in old}
    e.setdefault("group", "apostle"); e.setdefault("sub", "")
    e.update({"cat": cat, "name": name, "label": label, "version": ver, "pngs": pages, "missing": [], "sig": sig,
              "gz": True, "thumb": False, "added": now, "v": "%s-%x" % (sig, now), "source": "사용자 제공 파일"}, **extra_meta)
    if wl:
        e["wl"] = wl
    xpath = os.path.join(U.SITE, "manifest.json")
    extra = json.load(open(xpath, encoding="utf-8"))
    extra["items"] = [x for x in extra["items"] if (x["cat"], x["name"]) != (cat, name)] + [e]
    extra["generated"] = now
    extra["count"] = len(extra["items"])
    extra["version"] = hashlib.md5(json.dumps([(i["cat"], i["name"], i.get("sig", "")) for i in extra["items"]]).encode()).hexdigest()[:12]
    json.dump(extra, open(xpath, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print("추가: %s (%s) Spine %s, 텍스처 %d장%s" % (label, cat, ver, len(pages), " — '볼 수 없음' 교체" if old else ""))


if __name__ == "__main__":
    main()
