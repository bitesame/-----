#!/usr/bin/env python3
"""나무위키에서 모은 자료 → extra/namu.json + 이미지 파일.

입력 (모두 updater/ 안, 브라우저로 나무위키에서 모은 것)
  namu_icons.tsv        '종족:요정'/'성격:순수' <TAB> 이미지키
  namu_personality.tsv  성격 <TAB> 사도 영문이름들(쉼표)
  namu_aside_skills.tsv 어사이드 영문이름 <TAB> 이미지키1 <TAB> 이미지키2 <TAB> 이미지키3
  (어사이드 아이콘·이름은 namu_aside_icons.py 가 만든 extra/aside_icons.json 사용)
출력
  extra/icons/*.webp, extra/aside3/<stem>_<n>.webp, extra/namu.json {icons, pers, aside}
"""
import io, json, os, re, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import update_from_viewer as U

PREFIX = "https://i.namu.wiki/i/UwUj6z1PunF79fTlzVdYH"
UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://namu.wiki/"}
ROMAN = {"요정": "fairy", "수인": "furry", "엘프": "elf", "정령": "spirit", "유령": "ghost", "용족": "dragon", "마녀": "witch",
         "미스틱": "mystic", "순수": "pure", "냉정": "cool", "광기": "mad", "활발": "jolly", "우울": "gloomy", "공명": "resonance"}


def fetch(key, path):
    if os.path.exists(path):
        return True
    from PIL import Image
    url = key if key.startswith("http") else PREFIX + key + ("" if key.endswith(".webp") else ".webp")
    try:
        data = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
        Image.open(io.BytesIO(data)).load()
    except Exception as e:
        print("  x 이미지 받기 실패:", os.path.basename(path), e)
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "wb").write(data)
    time.sleep(0.25)
    return True


def norm(alt):
    a = re.sub(r"^(Trickcal|TR)\s+", "", alt.strip())
    a = re.sub(r"\s+N$", "", a)
    if re.match(r"^t[A-Z]", a):
        a = a[1:]
    return {"elice": "alice"}.get(a.lower(), a.lower())


def main():
    out = {"icons": {}, "pers": {}, "aside": {}}
    for line in open(os.path.join(HERE, "namu_icons.tsv"), encoding="utf-8"):
        if not line.strip():
            continue
        name, key = line.rstrip("\n").split("\t")
        kind, v = name.split(":")
        rel = "icons/%s_%s.webp" % ("race" if kind == "종족" else "pers", ROMAN[v])
        if fetch(key, os.path.join(U.SITE, rel)):
            out["icons"][v] = rel
    man = json.loads(U.get(U.SITE_BASE + "manifest.json?t=%d" % time.time()).decode("utf-8"))["items"]
    xm = os.path.join(U.SITE, "manifest.json")
    if os.path.exists(xm):
        man += json.load(open(xm, encoding="utf-8"))["items"]
    chars = {i.get("char") for i in man if i["group"] in ("apostle", "battle") and i.get("char")}
    miss = []
    for line in open(os.path.join(HERE, "namu_personality.tsv"), encoding="utf-8"):
        if not line.strip():
            continue
        p, names = line.rstrip("\n").split("\t")
        for n in names.split(","):
            c = norm(n)
            if c in chars:
                out["pers"][c] = p
            else:
                miss.append(n)
    print("성격: %d명 연결, 못 찾음 %d: %s" % (len(out["pers"]), len(miss), ", ".join(miss)))
    icons = json.load(open(os.path.join(U.SITE, "aside_icons.json"), encoding="utf-8"))
    asides = sorted({i["name"] for i in man if i["group"] == "aside"})
    sk = os.path.join(HERE, "namu_aside_skills.tsv")
    rows = [l.rstrip("\n").split("\t") for l in open(sk, encoding="utf-8") if l.strip()] if os.path.exists(sk) else []
    used = set()

    def stem_of(alt):
        if alt.endswith("..."):
            c = [s for s in asides if s.startswith(alt[:-3].lower()) and s not in used]
            return c[0] if len(c) == 1 else None
        for c in (alt.lower() + "aside", re.sub(r"\d+$", "", alt.lower()) + "aside"):
            if c in asides:
                return c
    rows.sort(key=lambda r: r[0].endswith("..."))   # 정확한 이름부터 짝을 지어야 '...' 짝 찾기가 정확함
    for r in rows:
        alt, keys = r[0], [k for k in r[1:] if k]
        stem = stem_of(alt)
        if not stem:
            print("  ? 짝을 못 찾음:", alt); continue
        used.add(stem)
        imgs = []
        for n, k in enumerate(keys[:3], 1):
            rel = "aside3/%s_%d.webp" % (stem, n)
            if fetch(k, os.path.join(U.SITE, rel)):
                imgs.append({"img": rel, "name": "어사이드 이미지 %d" % n})
        if not imgs:
            continue
        ic = icons.get(stem, {})
        label = ic.get("label") or stem
        m = re.match(r"^(.*) \((.*)\)$", label)
        name, owner = (m.group(1), m.group(2)) if m else (label, label)
        if not ic:   # 나무위키 어사이드 아이콘이 아직 없는 사도
            owner = U.NAMES.get("characters", {}).get(stem[:-5]) or {"crepetasteful": "크레페(맛들림)"}.get(stem[:-5], stem[:-5])
            name = "어사이드"
        out["aside"][stem] = {"owner": owner, "name": name, "icon": ic.get("img", ""), "imgs": imgs}
    print("어사이드 이미지: 사도 %d명" % len(out["aside"]))
    json.dump(out, open(os.path.join(U.SITE, "namu.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)


if __name__ == "__main__":
    main()
