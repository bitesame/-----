#!/usr/bin/env python3
"""뮤뮤에서 뽑아 둔 게임 파일의 어사이드 떡상(레벨 확장) 전/후 이미지 → extra/aside_limit.json + extra/asidelimit/*.webp

사용 (PC 에서만, UnityPy 필요): python updater/import_aside_limit.py [asideicons 폴더]
- asideicon_<사도>                  떡상 전
- asideicon_<사도>_limitlevelbreak  떡상 후
무손실 WebP 로 저장하고 원본과 픽셀이 같은지 확인한다. 읽을 수 없는(암호화된) 파일은 건너뛰고 알려준다.
"""
import io, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.join(HERE, "..", "extra")
PKG = "com.epidgames.trickcalrevive"
SRC = os.path.join(os.path.expanduser("~"), "Documents", "MuMuSharedFolder", "extracted_apks", PKG, PKG,
                   "files", "Packages", "rawsprites", "asideicons")
SUFFIX = "_limitlevelbreak"


def load_image(path):
    import UnityPy
    if open(path, "rb").read(7) != b"UnityFS":
        raise RuntimeError("읽을 수 없는 형식")
    objs = list(UnityPy.load(path).objects)
    for kind in ("Sprite", "Texture2D"):
        for o in objs:
            if o.type.name == kind:
                return o.read().image.convert("RGBA")
    raise RuntimeError("이미지 없음")


def save(im, path):
    from PIL import Image
    b = io.BytesIO()
    im.save(b, "WEBP", lossless=True, exact=True, quality=80, method=6)
    assert Image.open(io.BytesIO(b.getvalue())).convert("RGBA").tobytes() == im.tobytes()
    open(path, "wb").write(b.getvalue())


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else SRC
    out = os.path.join(SITE, "asidelimit")
    os.makedirs(out, exist_ok=True)
    names = set(os.listdir(src))
    res, bad, same, sizes = {}, [], [], {}
    for n in sorted(names):
        if not (n.startswith("asideicon_") and n.endswith(SUFFIX)):
            continue
        who = n[len("asideicon_"):-len(SUFFIX)]
        try:
            before, after = load_image(os.path.join(src, "asideicon_" + who)), load_image(os.path.join(src, n))
        except Exception as e:
            bad.append("%s (%s)" % (who, e)); continue
        if before.size == after.size and before.tobytes() == after.tobytes():
            same.append(who)
        sizes[after.size] = sizes.get(after.size, 0) + 1
        save(before, os.path.join(out, who + "_1.webp"))
        save(after, os.path.join(out, who + "_2.webp"))
        res[who + "aside"] = {"before": "asidelimit/%s_1.webp" % who, "after": "asidelimit/%s_2.webp" % who}
    json.dump(res, open(os.path.join(SITE, "aside_limit.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    aside = json.load(open(os.path.join(SITE, "namu.json"), encoding="utf-8"))["aside"]
    single = sorted(n for n in names if not n.endswith(SUFFIX) and n + SUFFIX not in names)
    print("떡상 이미지 %d명, 크기 %s" % (len(res), sizes))
    print("전후 그림이 같음:", same)
    print("못 읽음:", bad)
    print("떡상 파일이 없는 어사이드:", single)
    print("어사이드 이미지 탭에 없는 사도:", sorted(set(res) - set(aside)), "/ 떡상이 없는 사도:", sorted(set(aside) - set(res)))


if __name__ == "__main__":
    main()
