#!/usr/bin/env python3
"""나무위키 사도 문서의 '어사이드' 이미지 → 우리 사이트 어사이드 목록의 썸네일.

입력: updater/namu_aside_icons.tsv  (영문이름<TAB>이미지키<TAB>어사이드 이름)  — 브라우저로 나무위키에서 모은 목록
출력: extra/aside/<stem>.webp, extra/aside_icons.json  {stem: {img, label}}
"""
import io, json, os, re, sys, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import update_from_viewer as U

PREFIX = "https://i.namu.wiki/i/UwUj6z1PunF79fTlzVdYH"
UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://namu.wiki/"}
OUT = os.path.join(U.SITE, "aside")


def main():
    from PIL import Image
    man = json.loads(U.get(U.SITE_BASE + "manifest.json?t=%d" % time.time()).decode("utf-8"))["items"]
    xm = os.path.join(U.SITE, "manifest.json")
    if os.path.exists(xm):
        man += json.load(open(xm, encoding="utf-8"))["items"]
    asides = {}
    for it in man:
        if it["group"] == "aside":
            asides[it["name"]] = it
    stems = sorted(asides)
    rows = [l.rstrip("\n").split("\t") for l in open(os.path.join(HERE, "namu_aside_icons.tsv"), encoding="utf-8") if l.strip()]
    exact = {}
    for alt, key, name in rows:
        if not alt.endswith("..."):
            s = next((c for c in (alt.lower() + "aside", re.sub(r"\d+$", "", alt.lower()) + "aside") if c in asides), None)
            if s:
                exact[s] = (alt, key, name)
    used = set(exact)
    match = dict(exact)
    for alt, key, name in rows:
        if alt.endswith("..."):
            pre = alt[:-3].lower()
            cand = [s for s in stems if s.startswith(pre) and s not in used]
            if len(cand) == 1:
                match[cand[0]] = (alt, key, name); used.add(cand[0])
            else:
                print("  ? 짝을 못 찾음:", alt, name, cand)
        elif not any(c in asides for c in (alt.lower() + "aside", re.sub(r"\d+$", "", alt.lower()) + "aside")):
            print("  ? 우리 사이트에 없는 어사이드:", alt, name)
    os.makedirs(OUT, exist_ok=True)
    result = {}
    for stem, (alt, key, name) in sorted(match.items()):
        path = os.path.join(OUT, stem + ".webp")
        if not os.path.exists(path):
            url = PREFIX + key + (".webp" if not key.startswith("http") else "")
            try:
                data = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
                im = Image.open(io.BytesIO(data)); im.load()
            except Exception as e:
                print("  x 이미지 받기 실패:", stem, e); continue
            open(path, "wb").write(data)
            time.sleep(0.3)
        it = asides[stem]
        owner = it.get("label", "")
        m = re.search(r"\(([^()]*(?:\([^()]*\))?[^()]*)\)\s*$", owner)
        owner_name = U.NAMES.get("characters", {}).get(stem[:-5]) or {"iris": "아이리스", "crepetasteful": "크레페(맛들림)"}.get(stem[:-5]) \
            or (m.group(1) if m else "")
        if re.fullmatch(r"[a-z0-9]+", owner_name or ""):
            owner_name = ""
        name = re.sub(r"\[\d+\]$", "", name).strip()
        result[stem] = {"img": "aside/%s.webp" % stem, "label": "%s (%s)" % (name, owner_name) if owner_name and name else (name or owner)}
    json.dump(result, open(os.path.join(U.SITE, "aside_icons.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    missing = [s for s in stems if s not in result]
    print("어사이드 %d개 중 이미지 %d개 / 없음 %d개: %s" % (len(stems), len(result), len(missing), ", ".join(missing)))


if __name__ == "__main__":
    main()
