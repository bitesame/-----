#!/usr/bin/env python3
"""뷰어의 영어판(글로벌) 전투 skel 을 가져와 각 캐릭터 밑에 '(영어판)' 스킨으로 추가.

- 영어판은 skel 만 다르고 텍스처·atlas 는 한국판 전투 모델과 같음 → skel 만 저장, 텍스처는 한국판 것을 씀(texOf)
- 다시 실행하면 이미 넣은 것은 건너뜀
"""
import gzip, hashlib, json, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import update_from_viewer as U


def main():
    vj = json.loads(U.get(U.VIEWER + "characters.json?t=%d" % time.time()).decode("utf-8"))
    man = json.loads(U.get(U.SITE_BASE + "manifest.json?t=%d" % time.time()).decode("utf-8"))["items"]
    xp = os.path.join(U.SITE, "manifest.json")
    extra = json.load(open(xp, encoding="utf-8"))
    xitems = extra["items"]
    by = {}
    for i in man + xitems:          # extra 쪽이 나중 → 우선
        by[(i["cat"], i["name"])] = i
    now = int(time.time())
    added, skipped, failed = 0, 0, []
    for c in vj["characters"]:
        for s in c.get("skins", []):
            bm = s.get("battleModel") or {}
            en = bm.get("enSkelFile")
            if not en:
                continue
            stem = bm["skelFile"][:-5].lower()
            ko = by.get(("ingame/hero/" + stem, stem))
            if not ko or ko.get("unavailable"):
                failed.append("%s: 한국판 전투 모델이 우리 사이트에 없음" % stem); continue
            name = stem + "_en"
            cat = "ingame/hero/" + name
            if (cat, name) in by and not by[(cat, name)].get("unavailable"):
                skipped += 1; continue
            skel = U.get(U.CDN + U.q(bm["path"] + "/" + en))
            if not skel:
                failed.append("%s: 영어판 파일 없음" % stem); continue
            ver = skel[9:9 + skel[8] - 1].decode("ascii", "replace")
            if not ver.startswith("4.1"):
                failed.append("%s: Spine %s" % (stem, ver)); continue
            d = os.path.join(U.SITE, "assets", "spine", *cat.split("/"), name)
            os.makedirs(d, exist_ok=True)
            gz = gzip.compress(skel, compresslevel=9, mtime=0)
            assert gzip.decompress(gz) == skel
            open(os.path.join(d, name + ".skel.gz"), "wb").write(gz)
            sig = hashlib.md5(skel).hexdigest()[:10]
            e = {"cat": cat, "name": name, "group": "battle", "sub": "", "version": ver, "pngs": [], "missing": [],
                 "sig": sig, "gz": True, "thumb": False, "added": now, "v": "%s-%x" % (sig, now),
                 "source": "trickcalreviveviewer.site", "texOf": {"cat": ko["cat"], "name": ko["name"]},
                 "enDiff": bm.get("enDiffAnims") or []}
            for k in ("char", "charLabel", "race", "star", "role", "pos"):
                if k in ko:
                    e[k] = ko[k]
            e["skinNo"] = (ko.get("skinNo") or 0) + 0.5
            e["skin"] = (ko.get("skin") or "기본") + " (영어판)"
            e["label"] = (ko.get("label") or stem) + " (영어판)"
            xitems[:] = [x for x in xitems if (x["cat"], x["name"]) != (cat, name)] + [e]
            added += 1
            time.sleep(0.2)
    extra["generated"] = now
    extra["count"] = len(xitems)
    extra["version"] = hashlib.md5(json.dumps([(i["cat"], i["name"], i.get("sig", "")) for i in xitems]).encode()).hexdigest()[:12]
    json.dump(extra, open(xp, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    print("영어판 추가 %d, 이미 있음 %d, 못 넣음 %d %s" % (added, skipped, len(failed), failed[:10]))


if __name__ == "__main__":
    main()
