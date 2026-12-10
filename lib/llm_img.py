import io
from pathlib import Path
import struct

from lib.util import stackTrace

from PIL import Image, ImageFilter
import sys


def getImgDim(bts):

    # detecting svg xml outputs before binary png header check
    head = bts[:128].lstrip()
    if head.startswith(b"<svg") or head.startswith(b"<?xml"):
        return "svg"

    # extracting width and height from png ihdr chunk bytes 16..24
    if len(bts) >= 24 and bts[:8] == b"\x89PNG\r\n\x1a\n":
        w, h = struct.unpack(">II", bts[16:24])
        return f"{w}x{h}"
    return "1024x1024"


def extFromMime(mimeType):

    # mapping response mime type to file extension
    mt = (mimeType or "").lower().strip()
    if mt == "image/svg+xml":
        return ".svg"
    if mt in ["image/jpeg", "image/jpg"]:
        return ".jpg"
    if mt == "image/webp":
        return ".webp"
    return ".png"


def exceeding2k(imgSize):

    # rejecting 4k/8k presets and custom dimensions exceeding 2048px for masked edits
    szStr = str(imgSize or "").strip().upper()
    if szStr in ["4K", "8K"]:
        return True
    if "X" in szStr:
        prts = szStr.split("X")
        if len(prts) == 2 and prts[0].isdigit() and prts[1].isdigit():
            if int(prts[0]) > 2048 or int(prts[1]) > 2048:
                return True
    return False


def prepareMaskPng(pthMask: Path, pthBase: Path, dilationPx: int = 0):

    # validating base opacity, matching dimensions, and binarizing mask to lossless png
    try:
        with Image.open(pthBase) as baseImg:
            baseW, baseH = baseImg.size
            baseHasAlpha = baseImg.mode in ("RGBA", "LA") or (baseImg.mode == "P" and "transparency" in baseImg.info)
            if baseHasAlpha:
                aMin, _ = baseImg.convert("RGBA").getchannel("A").getextrema()
                if aMin < 255:
                    print(f"[chat_completion] base image '{pthBase.name}' has transparent pixels; masked edits require opaque base image.")
                    sys.exit(-1)

        with Image.open(pthMask) as rawMask:
            maskW, maskH = rawMask.size
            if (maskW, maskH) != (baseW, baseH):
                print(f"[chat_completion] mask dimension mismatch: '{pthMask.name}' is {maskW}x{maskH}, base '{pthBase.name}' is {baseW}x{baseH}.")
                sys.exit(-1)

            # binarizing alpha channel when transparent pixels exist; otherwise thresholding luminance
            maskHasAlpha = rawMask.mode in ("RGBA", "LA") or (rawMask.mode == "P" and "transparency" in rawMask.info)
            useAlpha = False
            if maskHasAlpha:
                alphaCh = rawMask.convert("RGBA").getchannel("A")
                aMin, _ = alphaCh.getextrema()
                if aMin < 255:
                    useAlpha = True

            if useAlpha:
                maskL   = alphaCh.point(lambda p: 255 if p >= 128 else 0, mode="L")
                srcMode = "alpha"
            else:
                maskL   = rawMask.convert("L").point(lambda p: 255 if p >= 128 else 0, mode="L")
                srcMode = "luma"

            # applying optional morphological dilation to expand editable white mask boundary
            if dilationPx > 0:
                maskL = maskL.filter(ImageFilter.MaxFilter(size=dilationPx * 2 + 1))

            # rejecting all-black masks before api call
            if maskL.getbbox() is None:
                print(f"[chat_completion] mask '{pthMask.name}' has no white pixels (all-black mask rejected by api).")
                sys.exit(-1)

            buf = io.BytesIO()
            maskL.save(buf, format="PNG")
            return buf.getvalue(), srcMode
    except SystemExit:
        raise
    except Exception as exc:
        stackTrace(exc)
        print(f"[chat_completion] failed to prepare mask {pthMask}")
        sys.exit(-1)