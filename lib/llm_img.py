import base64
import io
from pathlib import Path
import re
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


def parseInteractionId(pth: Path):

    # extracting interaction_id from yaml frontmatter block at top of rsp markdown
    if not pth.exists():
        return None
    try:
        txt = pth.read_text(encoding="utf-8")
        # matching leading yaml frontmatter delimited by --- lines
        fmMatch = re.match(r"^---\s*\n(.*?)\n---", txt, re.DOTALL)
        if not fmMatch:
            return None
        # matching interaction_id key with optional single or double quotes
        idMatch = re.search(r"^interaction_id:\s*[\"']?([^\s\"']+)[\"']?\s*$", fmMatch.group(1), re.MULTILINE)
        if idMatch:
            return idMatch.group(1).strip()
        return None
    except Exception as exc:
        stackTrace(exc)
        print(f"[llm_img] failed to parse interaction_id from {pth}")
        return None


def parseReqFrontmatter(txt):

    # extracting optional yaml frontmatter overrides and stripping block from prompt text
    meta = {}
    fmMatch = re.match(r"^---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", txt, re.DOTALL)
    if not fmMatch:
        return meta, txt

    fmBody = fmMatch.group(1)
    cleanTxt = txt[fmMatch.end():].strip()

    for idx1, key in enumerate(["parent", "parent_interaction_id"]):
        m = re.search(rf"^{key}:\s*[\"']?([^\s\"']+)[\"']?\s*$", fmBody, re.MULTILINE)
        if m:
            meta[key] = m.group(1).strip()

    return meta, cleanTxt


def collectImgFiles(dirScan: Path, dirChat: Path, imgSize, excludeDirs=None):

    # collecting image files recursively and pairing [filename]-mask.png
    filesOut     = []
    totalSize    = 0
    cntImgs      = 0
    hasMask      = False
    rawImgs      = []
    siblingMasks = []
    dirExtImgs   = dirChat / "extracted_images"
    exclSet      = set(excludeDirs) if excludeDirs else set()
    exclSet.add("extracted_images")

    try:
        for idx1, pthImg in enumerate(dirScan.rglob("*")):
            if not pthImg.is_file():
                continue
            relParts = pthImg.relative_to(dirChat).parts
            isExcluded = False
            for idx2, partName in enumerate(relParts[:-1]):
                if partName in exclSet:
                    isExcluded = True
                    break
            if isExcluded:
                continue

            if pthImg.suffix.lower() in [".png", ".jpg", ".jpeg"]:
                if pthImg.stem.lower().endswith("-mask"):
                    if pthImg.suffix.lower() != ".png":
                        print(f"[chat_completion] mask '{pthImg.name}' must be lossless .png, not {pthImg.suffix}.")
                        sys.exit(-1)
                    siblingMasks.append(pthImg)
                else:
                    rawImgs.append(pthImg)

        matchedSiblingMasks = set()
        cntMasks            = 0
        maskDilationPx      = 0  # prepared dilation parameter

        for idx1, pthImg in enumerate(rawImgs):
            sz       = pthImg.stat().st_size
            mimeType = "image/png" if pthImg.suffix.lower() == ".png" else "image/jpeg"

            # resolving mask from sibling path first, falling back to extracted_images
            pthMaskSib = pthImg.parent / f"{pthImg.stem}-mask.png"
            pthMaskExt = dirExtImgs    / f"{pthImg.stem}-mask.png"
            pthMask    = None
            if pthMaskSib.exists():
                pthMask = pthMaskSib
                matchedSiblingMasks.add(pthMaskSib.resolve())
            elif pthMaskExt.exists():
                pthMask = pthMaskExt

            refType = None
            if pthMask is not None:
                cntMasks += 1
                hasMask   = True
                if cntMasks > 1:
                    print("[chat_completion] api allows at most 1 MASK / BASE_IMAGE pair per turn.")
                    sys.exit(-1)
                refType = "BASE_IMAGE"

            totalSize += sz
            cntImgs   += 1
            filesOut.append({
                "category": "image",
                "path":     pthImg,
                "mime":     mimeType,
                "size":     sz,
                "refType":  refType,
            })
            pthImgRel = pthImg.relative_to(dirChat)
            tagInfo   = f" [{refType}]" if refType else ""
            print(f"\t  {mimeType:12} {str(pthImgRel):24} {sz/1024:5.1f} kB{tagInfo}")

            if pthMask is not None:
                maskBts, maskMode = prepareMaskPng(pthMask, pthImg, dilationPx=maskDilationPx)
                szMask            = len(maskBts)
                totalSize        += szMask
                cntImgs          += 1
                filesOut.append({
                    "category": "image",
                    "path":     pthMask,
                    "mime":     "image/png",
                    "size":     szMask,
                    "bytes":    maskBts,
                    "refType":  "MASK",
                })
                pthMaskRel = pthMask.relative_to(dirChat)
                print(f"\t  {'image/png':12} {str(pthMaskRel):24} {szMask/1024:5.1f} kB [MASK {maskMode}, dil={maskDilationPx}]")

        # rejecting orphaned sibling masks without matching base image
        for idx1, pthOrph in enumerate(siblingMasks):
            if pthOrph.resolve() not in matchedSiblingMasks:
                print(f"[chat_completion] orphaned mask '{pthOrph.relative_to(dirChat)}' has no matching base image.")
                sys.exit(-1)

        # enforcing 2k resolution cap for binary mask edits
        if hasMask and exceeding2k(imgSize):
            print(f"[chat_completion] image_size '{imgSize}' exceeds 2K cap for binary mask edits.")
            sys.exit(-1)

    except SystemExit:
        raise
    except Exception as exc:
        stackTrace(exc)
        print(f"[llm_img] failed to collect image files in {dirScan}")

    return filesOut, totalSize, cntImgs, hasMask


def buildNbInput(txt, filesToProcess, dirChat: Path):

    # building interactions api input array from prompt text and turn-1 attachments
    inpBlocks = []

    if txt != "":
        inpBlocks.append({
            "type": "text",
            "text": txt,
        })

    try:
        for idx1, fObj in enumerate(filesToProcess):
            pthF = fObj["path"]
            cat  = fObj["category"]
            lg   = fObj.get("lang", "")

            if cat == "code":
                if "content" in fObj:
                    fileCnt = fObj["content"]
                else:
                    fileCnt = pthF.read_text(encoding="utf-8")
                pthRel = pthF.relative_to(dirChat)
                inpBlocks.append({
                    "type": "text",
                    "text": f"File `{pthRel}`:\n```{lg} \n{fileCnt}\n```\n",
                })

            elif cat == "context":
                bts = pthF.read_bytes()
                inpBlocks.append({
                    "type":      "document",
                    "data":      base64.b64encode(bts).decode("utf-8"),
                    "mime_type": fObj["mime"],
                })

            elif cat == "image":
                bts     = fObj["bytes"] if "bytes" in fObj else pthF.read_bytes()
                refType = fObj.get("refType")
                pthRel  = pthF.relative_to(dirChat)

                # interleaving filename label so model maps prompt references to attached images
                if refType != "MASK":
                    inpBlocks.append({
                        "type": "text",
                        "text": f"Attached image `{pthRel.as_posix()}`:",
                    })

                imgBlk  = {
                    "type":      "image",
                    "data":      base64.b64encode(bts).decode("utf-8"),
                    "mime_type": fObj["mime"],
                }
                # attaching interactions api annotations instead of legacy types.ImageMetadata
                if refType == "BASE_IMAGE":
                    imgBlk["annotations"] = [
                        {
                            "type":           "image_metadata",
                            "reference_type": "base_image",
                        }
                    ]
                elif refType == "MASK":
                    imgBlk["annotations"] = [
                        {
                            "type":           "image_metadata",
                            "reference_type": "mask",
                        }
                    ]
                inpBlocks.append(imgBlk)
    except Exception as exc:
        stackTrace(exc)
        print("[llm_img] failed to build interactions input blocks")

    return inpBlocks


def formatNbRspMd(
        interactionId, mdl, imgSize, imgAspectRatio, 
        thinkingLvl, savedImgRels, nbTextBuf, thoughtBuf, 
        usg, groundingUrls, prevInteractionId=None,
    ):

    # building local audit receipt with yaml frontmatter for multi-turn chaining
    lines = [
        "---",
        f"interaction_id: {interactionId or ''}",
    ]
    if prevInteractionId:
        lines.append(f"previous_interaction_id: {prevInteractionId}")
    lines.extend([
        f"model: {mdl}",
        f"image_size: {imgSize}",
        f"aspect_ratio: {imgAspectRatio or 'auto'}",
        f"thinking_level: {str(thinkingLvl).lower()}",
        "---",
        "",
    ])

    if len(savedImgRels) > 0:
        for idx1, imgEntry in enumerate(savedImgRels):
            pthRel = imgEntry[0]
            dimStr = imgEntry[1]
            mimeTp = imgEntry[2]
            relPosix = pthRel.as_posix()
            lines.append(f"![{pthRel.name}]({relPosix})")
            lines.append(f"- file: `{relPosix}` (`{dimStr}`, `{mimeTp}`)")
            lines.append("")

    if len(nbTextBuf) > 0:
        lines.append("## Model Text")
        lines.append("\n".join(nbTextBuf))
        lines.append("")

    if usg is not None:
        lines.append("## Usage Metadata")
        usgFields = [
            ("total_input_tokens",    "prompt_token_count",     "input_tokens"),
            ("total_thought_tokens",  "thoughts_token_count",   "thought_tokens"),
            ("total_output_tokens",   "candidates_token_count", "output_tokens"),
            ("total_cached_tokens",   "cached_content_token_count", "cached_tokens"),
            ("total_tool_use_tokens", "tool_use_prompt_token_count", "tool_use_tokens"),
            ("total_tokens",          "total_token_count",      "total_tokens"),
        ]
        for idx1, row in enumerate(usgFields):
            val = getattr(usg, row[0], None)
            if val is None:
                val = getattr(usg, row[1], None)
            if val is not None:
                lines.append(f"- {row[2]}: {val}")
        lines.append("")

    if len(groundingUrls) > 0:
        lines.append("## Grounding Sources")
        for idx1, gUrl in enumerate(groundingUrls):
            lines.append(f"\t{idx1}: {gUrl}")
        lines.append("")

    if len(thoughtBuf) > 0:
        lines.append("## Thoughts")
        lines.append("<details>")
        lines.append("<summary>thought summary</summary>")
        lines.append("")
        lines.append("\n\n".join(thoughtBuf))
        lines.append("</details>")
        lines.append("")

    return "\n".join(lines)