import time
tImports = time.perf_counter()

import os
from   pathlib  import Path
import json
import sys
import re
import struct
import io

from   PIL import Image, ImageFilter
from   markitdown import MarkItDown
from   google import genai
from   google.genai import types


from   lib.util             import stackTrace
from   lib.filesystem       import createNewReq, openInVsCode, dirConfigs, dirArchive


import httpx
from google.genai import errors


print(f"imports2 {time.perf_counter() - tImports:.1f}s")




FILE_NAME_PATTERN  = re.compile(r"File\s+`([^`]+)`:")
FENCE_OPEN_PATTERN = re.compile(r"^(`{3,})(.*)$")

def breakoutBlocks(txt, minLinesToStrip=12, stripNamedFilesAlways=True):

    blocks = {}
    cleanedLines = []

    bl = []
    curLg = None
    curFn = None
    insideBlock = False
    fenceLen = 0
    openLine = ""

    for ln in txt.splitlines():
        strippedLine = ln.strip()

        if not insideBlock:
            # Dateinamen-Zeile nur außerhalb von Codeblöcken erkennen
            match = FILE_NAME_PATTERN.match(strippedLine)
            if match:
                curFn = match.group(1)
                cleanedLines.append(ln)
                continue

            # opening fence (3 backticks or more)
            fenceMatch = FENCE_OPEN_PATTERN.match(strippedLine)
            if fenceMatch:
                insideBlock = True
                fenceLen = len(fenceMatch.group(1))
                curLg = fenceMatch.group(2).strip().lower() or "plain"
                openLine = ln
                bl = []
                continue

            # if regular text between "File `...`:" and block => curFn reset
            if strippedLine:
                curFn = None

            cleanedLines.append(ln)

        else:
            # closing fence - at least as long as opening
            isClosingFence = (
                len(strippedLine) >= fenceLen
                and set(strippedLine) == {"`"}
            )

            if isClosingFence:
                insideBlock = False
                content = "\n".join(bl)

                blocks.setdefault(curLg, []).append({
                    "content": content,
                    "filename": curFn,
                })

                shouldStrip = (
                    (stripNamedFilesAlways and curFn is not None)
                    or len(bl) >= minLinesToStrip
                )

                if shouldStrip:
                    fileAttr = f' file="{curFn}"' if curFn else ""
                    cleanedLines.append(
                        f'<omitted_code_block{fileAttr} lang="{curLg}" '
                        f'lines="{len(bl)}" note="removed by harness; see latest context" />'
                    )
                else:
                    cleanedLines.append(openLine)
                    cleanedLines.extend(bl)
                    cleanedLines.append(ln)

                # reset curFn after every block
                curLg = None
                curFn = None
                bl = []
                fenceLen = 0
                openLine = ""
            else:
                bl.append(ln)

    # if answer terminated without closing fence
    if insideBlock:
        cleanedLines.append(openLine)
        cleanedLines.extend(bl)

    return blocks, "\n".join(cleanedLines)



def embeddedBlocks(pth):
    pth = Path(pth)
    txt = pth.read_text(encoding="utf-8")
    blocks, _ = breakoutBlocks(txt)
    return blocks


def blocksStore(blocks, outDir):

    outDir = Path(outDir)
    outDir.mkdir(parents=True, exist_ok=True)

    for idx1, language in enumerate(blocks):

        blockList = blocks[language]

        for idx2, blockObj in enumerate(blockList):

            cnt = blockObj["content"]
            fn  = blockObj["filename"]
            if fn:
                fn = Path(fn).name
            else:
                fn = f"{language}_block_{idx2 + 1}.{language}"

            pth = outDir / fn
            pth.write_text(cnt, encoding="utf-8")


def responseCompaction(txt, minLinesToStrip=12, stripNamedFilesAlways=True):
    _, cleaned = breakoutBlocks(
        txt,
        minLinesToStrip=minLinesToStrip,
        stripNamedFilesAlways=stripNamedFilesAlways,
    )
    return cleaned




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


def isImgSizeExceeding2k(imgSize):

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


def billing(usg, mdl, cntInpImgs=0, outImgDims=None):

    # defining standard per-million token rates without promotional discounts
    modelPricing = {
        "gemini-3.1-pro-preview": [
            [ "prompt_token_count",       2.00, "prompt / input"  ],
            [ "thoughts_token_count",    12.00, "thinking"        ],
            [ "candidates_token_count",  12.00, "response / output" ],
        ],
        "gemini-4-argon": [
            [ "prompt_token_count",       4.00, "prompt / input"  ],
            [ "thoughts_token_count",    20.00, "thinking"        ],
            [ "candidates_token_count",  20.00, "response / output" ],
        ],
        "gemini-4-carbon": [
            [ "prompt_token_count",       4.00, "prompt / input"  ],
            [ "thoughts_token_count",    20.00, "thinking"        ],
            [ "candidates_token_count",  20.00, "response / output" ],
        ],
        "gemini-4-neon": [
            [ "prompt_token_count",       3.00, "prompt / input"  ],
            [ "thoughts_token_count",    15.00, "thinking"        ],
            [ "candidates_token_count",  15.00, "response / output" ],
        ],
        "gemini-4-hydrogen": [
            [ "prompt_token_count",       1.50, "prompt / input"  ],
            [ "thoughts_token_count",     7.50, "thinking"        ],
            [ "candidates_token_count",   7.50, "response / output" ],
        ],

        # billing output images via api token representation
        #       2000 tokens for    4k img
        #       1120 tokens for 1k/2k img,
        #              at $120/1m
        #    = $0.24  per img
        #    = $0.134 per img or


        # older image stuff
        "gemini-3-pro-image": [
            [ "prompt_token_count",       2.00, "prompt / input"    ],
            [ "thoughts_token_count",    12.00, "thinking"          ],
            [ "candidates_token_count", 120.00, "response / output" ],
        ],
        # Deprecated - use nano-banana-2.1 / 3
        "gemini-3.1-flash-image": [
            [ "prompt_token_count",       0.50, "prompt / input"    ],
            [ "thoughts_token_count",     3.00, "thinking"          ],
            [ "candidates_token_count",  60.00, "response / output" ],
        ],
        "gemini-nano-banana-2.1": [
            # replacement for gemini-3.1-flash-image
            [ "prompt_token_count",       1.50, "prompt / input"    ],
            [ "thoughts_token_count",     7.50, "thinking"          ],
            [ "candidates_token_count",  30.00, "response / output" ],
        ],



        # 2026 december
        "gemini-nano-banana-3": [
            # RGBA transparency, layer decomposition, hard mask editing, upscaling, and layered SVGs
            [ "prompt_token_count",       1.50, "prompt / input"    ],
            [ "thoughts_token_count",     7.50, "thinking"          ],
            [ "candidates_token_count",  30.00, "response / output" ],
        ],
        "gemini-3.1-flash-lite-image": [
            # fast, lowest-cost
            [ "prompt_token_count",       0.25, "prompt / input"    ],
            [ "thoughts_token_count",     1.50, "thinking"          ],
            [ "candidates_token_count",  30.00, "response / output" ],
        ],


    }

    if not usg:
        return

    # falling back to default pro pricing when model is unmapped
    cfgMdl = modelPricing.get(mdl, modelPricing["gemini-3.1-pro-preview"])

    print(f"\t {' ':24} Tokens     Cost")

    cntTotal  = 0
    costTotal = 0.0

    for idx1, row in enumerate(cfgMdl):
        attrName = row[0]
        costPerM = row[1]
        lbl      = row[2]

        cntTok = getattr(usg, attrName, 0) or 0

        # skipping empty token categories
        if cntTok == 0:
            continue

        # computing cost from per-million rate and accumulating totals
        cntK       =  cntTok / 1000.0
        cost       = (cntTok / 1000000.0) * costPerM
        cntTotal  += cntTok
        costTotal += cost

        imgInfo = ""

        # appending input image count and per-image token average when images were uploaded
        if attrName == "prompt_token_count" and cntInpImgs > 0:
            cntImgTok = 0
            details = getattr(usg, "prompt_tokens_details", None)
            if details:
                for idx2, dtl in enumerate(details):
                    if "IMAGE" in str( getattr(dtl, "modality", "") ).upper():
                        cntImgTok += (getattr(dtl, "token_count", 0) or 0)
            if cntImgTok == 0:
                cntImgTok = cntInpImgs * 1120
            perImgK   = (cntImgTok / cntInpImgs) / 1000.0
            imgInfo = f"   - {cntInpImgs} imgs á {perImgK:.1f} k"

        # appending generated image count and pixel dimensions when output images exist
        if attrName == "candidates_token_count" and outImgDims and len(outImgDims) > 0:
            cntOut    = len(outImgDims)
            sfx       = "imgs" if cntOut > 1 else "img"
            imgInfo = f"   - for {cntOut} x {outImgDims[0]} {sfx}"

        print(f"\t {lbl + ':':24} {cntK:6.1f}k    ${cost:4.2f}{imgInfo}")

    cntTotalK = cntTotal / 1000.0
    print(f"\t {'Total Tokens:':24} {cntTotalK:6.1f}k    ${costTotal:4.2f}")


def formatBlockDiag(promptFb, finishRsn, finishMsg, safetyRtgs):

    lines = []
    blockKeywords = [
        "SAFETY",
        "PROHIBITED",
        "BLOCKLIST",
        "SPII",
        "RECITATION",
    ]

    # checking prompt-level rejection first
    blkRsn = getattr(promptFb, "block_reason", None) if promptFb else None
    blkMsg = getattr(promptFb, "block_reason_message", None) if promptFb else None
    if blkRsn:
        lines.append(f"[DIAG] cause: CENSORSHIP / PROMPT BLOCKED ({blkRsn})")
        if blkMsg:
            lines.append(f"[DIAG] prompt_block_message: {blkMsg}")

    # classifying candidate finish reason
    if finishRsn:
        rsnStr  = str(finishRsn).upper()
        isBlock = False
        for idx1, kw in enumerate(blockKeywords):
            if kw in rsnStr:
                isBlock = True
                break

        if isBlock:
            lines.append(f"[DIAG] cause: CENSORSHIP / OUTPUT BLOCKED ({finishRsn})")
        elif "NO_IMAGE" in rsnStr:
            lines.append(f"[DIAG] cause: MODEL DECLINED / NO_IMAGE ({finishRsn})")
        elif "MAX_TOKENS" in rsnStr:
            lines.append(f"[DIAG] cause: TOKEN LIMIT ({finishRsn})")
        else:
            lines.append(f"[DIAG] cause: {finishRsn}")

    if finishMsg:
        lines.append(f"[DIAG] finish_message: {finishMsg}")

    if not blkRsn and not finishRsn:
        lines.append("[DIAG] cause: UNKNOWN (api returned no finish_reason or prompt_feedback)")

    # dumping safety ratings from prompt and candidate
    allRtgs = []
    pRtgs = getattr(promptFb, "safety_ratings", None) if promptFb else None
    if pRtgs:
        for idx1, rtg in enumerate(pRtgs):
            allRtgs.append(("prompt", rtg))
    if safetyRtgs:
        for idx1, rtg in enumerate(safetyRtgs):
            allRtgs.append(("candidate", rtg))

    for idx1, tpl in enumerate(allRtgs):
        src  = tpl[0]
        rtg  = tpl[1]
        cat  = getattr(rtg, "category", None)
        prob = getattr(rtg, "probability", None)
        sev  = getattr(rtg, "severity", None)
        blk  = getattr(rtg, "blocked", None)
        lines.append(f"[DIAG] safety ({src}): {cat} | prob={prob} | sev={sev} | blocked={blk}")

    return "\n".join(lines)



def genCC(dirChat: Path, fileSeq: list, nextReq, nextRsp, configSet, isFullCtx=False, isGrounding=False):



  """
  As of March 2026, the following Gemini models are available for chat completion:

  Flash - cost-effective lightweight model

       gemini-3.1-pro-preview               1M context window, advanced reasoning, coding. 64k output tokens
       gemini-3-flash-preview               strong in coding, less reasoning depth, close to pro
       gemini-3.1-flash-lite                Cost-efficient, fast, high-volume.
       gemini-3.1-pro-preview-customtools   specifically for bash and custom tools.


  For image creation

      gemini-3-pro-image-preview
      gemini-3.1-flash-image-preview



  """

  # tracking elapsed time across pipeline stages
  t0 = time.perf_counter()

  isNanoBanana = False
  mdl       = "gemini-4-neon"
  #  gemini-4-neon   0.0  -  2.0
  #  coding:           0.0 - 0.1
  #  creative work -   >0.7+
  modelTemp    = 0.05
  rspFormat    = "text/plain"  # or None,  application/json


  if  (dirChat / "set.cfg").exists():
      configSet = (dirChat / "set.cfg").read_text(encoding="utf-8")
  else:
      (dirChat / "set.cfg").write_text(configSet, encoding="utf-8")



  # loading shared defaults before applying profile overrides
  defaults = dirConfigs / "_default.json"
  if not defaults.exists():
      print(f"{defaults} does not exist.")
      sys.exit(-1)
  try:
      with defaults.open("r", encoding="utf-8") as fileHandle:
          cfg = json.load(fileHandle)
  except Exception as exc:
      stackTrace(exc)
      print(f"[chat_completion] failed to load {defaults}")
      sys.exit(-1)


  fnCfg = Path(configSet)
  if fnCfg.suffix == ".md":
      fnCfg = fnCfg.stem
  if fnCfg.suffix == ".json":
      fnCfg = fnCfg.stem


  fnJson = fnCfg.with_suffix(".json")
  pthCfg = dirConfigs / fnJson

  if not pthCfg.exists():
      print(f"{pthCfg} does not exist '{fnCfg}'.")
      (dirChat / "set.cfg").unlink()
      sys.exit(-1)
  try:
      with pthCfg.open("r", encoding="utf-8") as fileHandle:
          cfgProf = json.load(fileHandle)
  except Exception as exc:
      stackTrace(exc)
      print(f"[chat_completion] failed to load {pthCfg}")
      sys.exit(-1)

  # merging profile settings over shared defaults
  # dict.update()
  cfg.update(cfgProf)


  isNanoBanana  = cfg.get("is_nano_banana", isNanoBanana)
  mdl           = cfg.get("model", mdl)
  modelTemp     = cfg.get("temperature", modelTemp)
  rspFormat     = cfg.get("response_format", rspFormat)
#   thinkingLvl   = cfg.get("thinking_level", "HIGH")
  thinkingLvl   = cfg.get("thinking_level", "MEDIUM")

  # strictly enforcing "grounding" key to match CLI argument and eliminate legacy fallbacks
  useGrounding   = cfg.get("grounding",        False)
  useUrlContext  = cfg.get("use_url_context",  False)
  useFullContext = cfg.get("use_full_context", False)

  maxUploadKb    = cfg.get("max_upload_kb",    512)

  # reading nano banana image parameters from config
  imgSize        = cfg.get("image_size",             "2K")
  imgAspectRatio = cfg.get("image_aspect_ratio",     None)
  imgBackground  = cfg.get("image_background",       "AUTO")
  imgSvgLayering = cfg.get("image_svg_layering",     False)
  imgOutMime     = cfg.get("image_output_mime_type", "image/png")

  compactResponses = cfg.get("compact_responses", True)
  compactExceptN = cfg.get("compact_except_n",  1)     # last x responses remain - others are cleansed

  # overriding command line switch with config
  if isGrounding:
      useGrounding = True
  if useFullContext:
      isFullCtx    = True

  print(f"\t  is_nano_banana     {isNanoBanana}")
  print(f"\t  model              {mdl}")
  if not isNanoBanana:
      print(f"\t  model temperature  {modelTemp}")
  #   print(f"\t  rspFormat          {rspFormat}")
  print(f"\t  useGrounding       {useGrounding}")
  print(f"\t  useUrlContext      {useUrlContext}")
  print(f"\t  isFullCtx          {isFullCtx}")
  print(f"\t  thinkingLvl        {thinkingLvl}")
  print(f"\t  maxUploadKb        {maxUploadKb} kB")
  if isNanoBanana:
      print(f"\t  image_size         {imgSize}")
      print(f"\t  image_aspect_ratio {imgAspectRatio}")
      print(f"\t  image_background   {imgBackground}")
      print(f"\t  image_svg_layering {imgSvgLayering}")
      print(f"\t  image_output_mime  {imgOutMime}")

  # system prompt
  fnSysPrompt  = fnCfg.with_suffix(".md")
  pthSysPrompt = dirConfigs / fnSysPrompt
  if not pthSysPrompt.exists():
      print(f"system prompt file {pthSysPrompt} does not exist.")
      sys.exit(-1)
  cntSysPrompt = pthSysPrompt.read_text(encoding="utf-8")
  dbg = cntSysPrompt.replace('\n', ' ',-1)
  dbg = re.sub(r'\s+', ' ', dbg)  # condense spaces
  dbg1 = dbg[    :120]
  dbg2 = dbg[ 120:240]
  dbg3 = dbg[ 240:360]

#   print(f"\tcfg name           {str(fnCfg).upper()}")
#   print(f"\tcfg name           {str(configSet).upper()}")


  print(f"\t{str(fnCfg).lower()+".md":8} {dbg1}")
  print(f"\t         {dbg2}")
  print(f"\t         {dbg3}")


  arcCtx = ""
  lenCtx = 0
  arcChats = []
  if isFullCtx:
      try:
          arcDir = dirArchive / configSet
          if arcDir.exists():
              for idx1, childDir in enumerate(arcDir.iterdir()):
                  # skipping direct children files (summaries), only processing directories
                  if not childDir.is_dir():
                      continue

                  mds = []
                  # sorting ensures chronological order if files are named req1, rsp1, etc.
                  mdFiles = list(childDir.glob("*.md"))
                  def numericKey(pth):
                      # extracting numeric sequence from filename to maintain conversation order
                      # handling optional hyphens and leading zeros (req1, req-01, rsp02)
                      match = re.search(r"(?:req|rsp)-?(\d+)", pth.stem, re.IGNORECASE)
                      if match:
                          return int(match.group(1))
                      return 0
                  mdFiles.sort(key=numericKey)

                  for idx1, mdFile in enumerate(mdFiles):
                      mdTxt = mdFile.read_text(encoding="utf-8").strip()
                      if mdTxt != "":
                          mds.append(f"File: {mdFile.name}\n{mdTxt}")

                  if len(mds) > 0:
                      # wrapping each archived chat in XML tags
                      # to isolate distinct historical sessions
                      joinedMds = "\n---\n".join(mds)
                      arcChats.append(f"<archived_chat directory=\"{childDir.name}\">\n{joinedMds}\n</archived_chat>")

              if len(arcChats) > 0:
                  # wrapping the entire archive block
                  # to isolate it from bleeding into the current request
                  print(f"\t  loading full context")
                  joinedChats = "\n\n".join(arcChats)
                  arcCtx = f"<archived_context>\nThe following are previous, resolved chat sessions for context:\n\n{joinedChats}\n</archived_context>\n\n"

      except Exception as exc:
          stackTrace(exc)
          print("[chat_completion] failed to load archive context")


  # build chat completion
  #    cnts = [
  #      Path("req1.md").read_text(),
  #      Path("rsp1.md").read_text(),
  #      Path("req2.md").read_text(),
  #    ]
  cnts = []
  cntsSize = len(cntSysPrompt)
  print(f"\t{str(fnCfg).lower()+".md":8} size                           {cntsSize/1024:5.1f} kB")


  # LAST message gets files attached - important for uploading changed code
  lastIdx = len(fileSeq) - 1
  cntInpImgs = 0
  hasMask    = False
  compactedBytes = 0


  if compactExceptN < 1:
    compactExceptList = set()
  else:
    uneven = []
    for i in range(len(fileSeq)):
        if i % 2 == 1:
            uneven.append(i)
    compactExceptList = set(uneven[-compactExceptN:])



  for idx, pthMarkdown in enumerate(fileSeq):

    txt = pthMarkdown.read_text(encoding="utf-8").strip()
    cntsSize += len(txt)

    if txt == "":
      print(f"  skipping empty file {pthMarkdown}")
      continue

    prts = []


    if idx == 0:

      # system prompt is injected at GenerateContentConfig() instead
      # not as cnts[0]

      if arcCtx != "":
        prts.append(
          types.Part.from_text(
            text= arcCtx
          )
        )
        lenCtx = float(len(arcCtx))
        print(f"\tadding {len(arcChats)} archived chats                {lenCtx/1024:5.1f} kB as context")


    if idx % 2 == 1  and  compactResponses  and   (idx not in compactExceptList):
        org = len(txt)
        txt = responseCompaction(txt)
        compactedBytes += org - len(txt)


    prts.append(
      types.Part.from_text(
          text= txt
      )
    )



    # attaching files ONLY to the latest user request
    #   preventing  "history rewriting" ?
    #   making sure the LLM evaluates the current file state against the new question
    if idx == lastIdx:

      print("\tadding  ? files context, code, images to recent message ...")


      # Reference uploaded python or images by natural language  "In the first image...",

      dynFileSize = 0
      filesToProcess  = []

      dirContext = dirChat / "context"
      dirContext.mkdir(parents=True, exist_ok=True)


      # warn about stray files or directories still in dirChat (instead of dirContext) and break
      strayItems = []
      for pthItem in dirChat.iterdir():
        if pthItem.is_dir():
          if pthItem.name == "context" or pthItem.name == "extracted_images" or pthItem.name.startswith("extracted_blocks_"):
            continue
          strayItems.append(pthItem.name + "/")
        elif pthItem.is_file():
          if pthItem.name in ["set.cfg", ".cache.cfg"]:
            continue
          if pthItem.suffix.lower() in [".png", ".jpg", ".jpeg"]:
            continue
          if re.match(r"^(?:req|rsp)-?\d+\.(?:md|json)$", pthItem.name, re.IGNORECASE):
            continue
          strayItems.append(pthItem.name)

      if len(strayItems) > 0:
        print(f"stray files in '{dirChat}' that belong into '{dirContext}':")
        for sItem in strayItems:
          print(f"\t   - {sItem}")
        print(f"move into {dirContext}")
        sys.exit(-1)

      # collecting text-based files (Code + Markdown)
      try:
        fileTypesTextAndCode = [
           [ "Markdown"   , "*.md"   ],
           [ "Text"       , "*.txt"  ],

           [ "bash"       , "*.sh"   ],

           [ "CSV"        , "*.csv"  ],
           [ "TSV"        , "*.tsv"  ],
           [ "Json"       , "*.json" ],
           [ "Yaml"       , "*.yaml" ],
           [ "XML"        , "*.xml"  ],
           [ "LSS"        , "*.lss"  ],  # limesurvey survey xml

           [ "HTML"       , "*.html" ],
           [ "JavaScript" , "*.js"   ],
           [ "CSS"        , "*.css"  ],

           [ "Python"     , "*.py"   ],


           [ "Golang"     , "*.go"   ],
           [ "Module"     , "*.mod"  ],
           [ "modSum"     , "*.sum"  ],
        ]
        for tp in fileTypesTextAndCode:
          matchedFiles = list( dirContext.rglob(tp[1]) )
          for idx1, pthF in enumerate(matchedFiles):

            # skipping output directories to prevent recursive feedback loops
            if "extracted_blocks_" in str(pthF):
                print(f"\t  {tp[0]:10} skipping {pthF.relative_to(dirContext)}")
                continue
            if "extracted_images" in str(pthF):
                print(f"\t  {tp[0]:10} skipping {pthF.relative_to(dirContext)}")
                continue

            sz = pthF.stat().st_size
            dynFileSize += sz
            filesToProcess.append({
                "category": "code",
                "path": pthF,
                "lang": tp[0],
                "size": sz
            })
            pthRel = pthF.relative_to(dirContext)
            print(f"\t  {tp[0]:10} {str(pthRel):26} {sz/1024:5.1f} kB")
      except Exception as exc:
        stackTrace(exc)
        print("[chat_completion] failed to collect coding files")

      # binary documents - PDFs, Microsoft Office
      try:
        # these are not processed by Google AI
        #   use markitdown switch
        uploadAsMarkdown = [
            [ "Microsoft Word"       , "*.docx"   , "application/vnd.openxmlformats-officedocument.wordprocessingml.document"     ],
            [ "Microsoft Powerpoint" , "*.pptx"   , "application/vnd.openxmlformats-officedocument.presentationml.presentation"   ],
            [ "Microsoft Excel"      , "*.xlsx"   , "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"           ],
        ]
        for tp in uploadAsMarkdown:
            mdConverter = MarkItDown()
            matchedFiles = list( dirContext.rglob(tp[1]) )
            for pthF in matchedFiles:
                res   = mdConverter.convert(str(pthF))
                mdCnt = res.text_content
                sz    = len(mdCnt.encode("utf-8"))
                dynFileSize += sz
                filesToProcess.append({
                    "category": "code",
                    "path": pthF,
                    "lang": "Markdown",
                    "size": sz,
                    "content": mdCnt
                })
                pthRel = pthF.relative_to(dirContext)
                print(f"\t  {tp[0]:10} {str(pthRel):26} {sz/1024:5.1f} kB (markitdown)")


        uploadAsBinary = [
            [ "PDF"                  , "*.pdf"    , "application/pdf"                                                             ],
        ]
        for tp in uploadAsBinary:
            matchedFiles = list( dirContext.rglob(tp[1]) )
            for pthF in matchedFiles:
                sz = pthF.stat().st_size
                dynFileSize += sz
                filesToProcess.append({
                    "category": "context",
                    "path": pthF,
                    "mime": tp[2],
                    "lang": tp[0],
                    "size": sz
                })
                pthRel = pthF.relative_to(dirContext)
                print(f"\t  {tp[0]:10} {str(pthRel):26} {sz/1024:5.1f} kB")


      except Exception as exc:
        stackTrace(exc)
        print("[chat_completion] failed to collect binary files in dir context")

      # collecting image files recursively
      try:
        rawImgs      = []
        siblingMasks = []
        dirExtImgs   = dirChat / "extracted_images"

        for idx1, pthImg in enumerate( dirChat.rglob("*") ):
          if "extracted_images" in str(pthImg):
            continue
          if pthImg.is_file() and pthImg.suffix.lower() in [".png", ".jpg", ".jpeg"]:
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

          dynFileSize += sz
          cntInpImgs  += 1
          filesToProcess.append({
              "category": "image",
              "path": pthImg,
              "mime": mimeType,
              "size": sz,
              "refType": refType,
          })
          pthImgRel = pthImg.relative_to(dirChat)
          tagInfo   = f" [{refType}]" if refType else ""
          print(f"\t  {mimeType:12} {str(pthImgRel):24} {sz/1024:5.1f} kB{tagInfo}")

          if pthMask is not None:
            maskBts, maskMode = prepareMaskPng(pthMask, pthImg, dilationPx=maskDilationPx)
            szMask            = len(maskBts)
            dynFileSize      += szMask
            cntInpImgs       += 1
            filesToProcess.append({
                "category": "image",
                "path": pthMask,
                "mime": "image/png",
                "size": szMask,
                "bytes": maskBts,
                "refType": "MASK",
            })
            pthMaskRel = pthMask.relative_to(dirChat)
            print(f"\t  {'image/png':12} {str(pthMaskRel):24} {szMask/1024:5.1f} kB [MASK {maskMode}, dil={maskDilationPx}]")

        # failing fast on orphaned sibling masks without matching base image
        for idx1, pthOrph in enumerate(siblingMasks):
          if pthOrph.resolve() not in matchedSiblingMasks:
            print(f"[chat_completion] orphaned mask '{pthOrph.relative_to(dirChat)}' has no matching base image.")
            sys.exit(-1)

        # enforcing 2k resolution cap on binary mask edits
        if hasMask and isImgSizeExceeding2k(imgSize):
          print(f"[chat_completion] image_size '{imgSize}' exceeds 2K cap for binary mask edits.")
          sys.exit(-1)
      except SystemExit:
        raise
      except Exception as exc:
        stackTrace(exc)
        print("[chat_completion] failed to collect image files")



      print(f"\tadding {len(filesToProcess):2} files context, code, images - {dynFileSize/1024:5.1f} kB" )
      # half a megabyte
      if dynFileSize > maxUploadKb * 1024:
          print(f"[chat_completion] total filesize {dynFileSize/1024:5.1f} kB exceeds {maxUploadKb} kB limit. Exiting.")
          sys.exit(-1)


      # processing collected files in a single pass
      try:
        for idx1, fObj in enumerate(filesToProcess):
          pthF = fObj["path"]
          cat  = fObj["category"]
          sz   = fObj["size"]
          lg   = fObj.get('lang', '')


          if cat == "code":
            if "content" in fObj:
              fileCnt = fObj["content"]
            else:
              fileCnt = pthF.read_text(encoding="utf-8")
            pthRel  = pthF.relative_to(dirChat)
            prts.append(
              types.Part.from_text(
                  text=f"File `{pthRel}`:\n```{lg} \n{fileCnt}\n```\n"
              )
            )
            # print(f"\t{lg:10} {str(pthRel):20} ({sz:8} bytes)")

          elif cat == "context":
            pthRel = pthF.relative_to(dirChat)
            bts    = pthF.read_bytes()
            prts.append(
                types.Part.from_bytes(
                    data=bts,
                    mime_type=fObj["mime"],
                )
            )
            # print(f"\t        {str(pthRel):20} ({sz:8} bytes)")

          elif cat == "image":
            bts     = fObj["bytes"] if "bytes" in fObj else pthF.read_bytes()
            refType = fObj.get("refType")
            if refType == "BASE_IMAGE":
              prts.append(
                  types.Part(
                      inline_data=types.Blob(
                          data=bts,
                          mime_type=fObj["mime"],
                      ),
                      image_metadata=types.ImageMetadata(
                          reference_type=types.ImageReferenceType.BASE_IMAGE,
                      ),
                  )
              )
            elif refType == "MASK":
              prts.append(
                  types.Part(
                      inline_data=types.Blob(
                          data=bts,
                          mime_type=fObj["mime"],
                      ),
                      image_metadata=types.ImageMetadata(
                          reference_type=types.ImageReferenceType.MASK,
                      ),
                  )
              )
            else:
              prts.append(
                  types.Part.from_bytes(
                      data=bts,
                      mime_type=fObj["mime"],
                  )
              )
            # print(f"\timage: {pthF.name:20} ({sz:8} bytes)")
      except Exception as exc:
        stackTrace(exc)
        print("[chat_completion] failed to append files to parts")


    # assigning role based on sequence index
    # using "model" instead of "assistant" to comply with Gemini SDK validation rules
    role = "user"
    if idx % 2 == 1:
       role = "model"

    el =  types.Content(
      role=role,
      parts=prts
    )

    cnts.append(el)

    print(f"\tmessages from this chat                 {cntsSize/1024:5.1f} kB")

    if compactedBytes > 0:
        print(f"\tstripped old code blocks                -{compactedBytes/1024:5.1f} kB saved")

    # create next request markdown and open in editor
    if (len(cnts)%2) == 0:
      createNewReq(dirChat, nextReq)





  tCli = time.perf_counter()
  print("\tcreating client...", end=" ")
  client = genai.Client(
      vertexai=True,
      api_key=os.environ.get("GOOGLE_CLOUD_API_KEY"),
  )
  print(f"done ({time.perf_counter() - tCli:.2f}s)")


  tools = None  # cannot be []

  if useGrounding:
    if tools is None:
        tools = []
    # `dynamic_threshold`  -  float between 0.0 and 1.0
    #   higher threshold  =>   model search only when it is highly uncertain
    tools.append(
        types.Tool(
            google_search=types.GoogleSearch(
                # dynamic_retrieval_config=types.DynamicRetrievalConfig(
                #     mode="MODE_DYNAMIC",
                #     dynamic_threshold=0.03
                # )
            ),
        ),
    )

  if useUrlContext:
    if tools is None:
        tools = []
    tools.append(
        types.Tool(
            url_context=types.UrlContext()
        )
    )

  mySafety = [
    types.SafetySetting(
        category="HARM_CATEGORY_HATE_SPEECH",
        threshold="BLOCK_NONE"
    ),types.SafetySetting(
        category="HARM_CATEGORY_DANGEROUS_CONTENT",
        threshold="BLOCK_NONE"
    ),types.SafetySetting(
        category="HARM_CATEGORY_SEXUALLY_EXPLICIT",
        threshold="BLOCK_NONE"
    ),types.SafetySetting(
        category="HARM_CATEGORY_HARASSMENT",
        threshold="BLOCK_NONE"
    ),
  ]




  cacheId = dirChat / ".cache.cfg"
  cache = None
  # 300kB   ~>>  32k token minimum
  if False and (lenCtx > 100 * 1024):

    # tools and caching are mutually exclusive
    # cache storage is expensive anyway

    if cacheId.exists():
        prevId = cacheId.read_text(encoding="utf-8").strip()
        try:
            print(f"\texisting cache {prevId}...")
            cache = client.caches.get(name=prevId)
        except Exception:
            print("\tcache expired or invalid. Creating new")
            cache = None
            cacheId.unlink()

    if not cache:
        print("\tbuilding new Context Cache...")
        try:
            static_parts = []
            if arcCtx != "":
                static_parts.append(types.Part.from_text(text=arcCtx))
            cache = client.caches.create(
                model=mdl,
                config=types.CreateCachedContentConfig(
                    # system_instruction=cntSysPrompt,   #  for simplicity of code, we always add sys prompt with system_instruction =
                    contents=[
                       types.Content(
                          role="user",
                          parts=static_parts,
                        ),
                    ],
                    # ttl="21600s", # keep alive for  6 hours
                    ttl="600s",   # keep alive for 10 min
                )
            )
            cacheId.write_text(cache.name, encoding="utf-8")
            print(f"\tcache created: {cache.name}")
        except Exception as exc:
            stackTrace(exc)
            print(f"\t[chat_completion] Failed to create cache (maybe under 32k tokens?)")



  cfg = types.GenerateContentConfig(

    system_instruction = cntSysPrompt,

    safety_settings = mySafety,

    temperature = modelTemp,

    max_output_tokens = 65535,

    response_mime_type = rspFormat,

    # passing None if empty to avoid API validation errors
    tools = tools,

    thinking_config=types.ThinkingConfig(
      thinking_level=thinkingLvl,
    ),

    # preventing model from cutting answers short
    # no longer supported with gemini-4-argon
    # presence_penalty  = 0.1,
    # frequency_penalty = 0.1,

    cached_content = cache.name if cache else None,
  )


  if isNanoBanana:

    # enforcing png output when transparent background is requested
    if imgBackground == "TRANSPARENT" and imgOutMime != "image/png":
        print("\t[warn] transparent background requires image/png; overriding output_mime_type")
        imgOutMime = "image/png"

    imgCfgArgs = {
        "image_size":       imgSize,
        "output_mime_type": imgOutMime,
        "background":       imgBackground,
    }

    # omitting aspect_ratio when unset or when custom WIDTHxHEIGHT is specified
    if imgAspectRatio and ("x" not in str(imgSize).lower()):
        imgCfgArgs["aspect_ratio"] = imgAspectRatio

    # enabling layered svg task only when explicitly configured
    if imgSvgLayering:
        if hasMask:
            print("[chat_completion] binary mask editing cannot be combined with image_svg_layering.")
            sys.exit(-1)
        imgCfgArgs["task"] = "SVG_LAYERING"

    # disabling tools for svg layering because api rejects grounding with SVG_LAYERING
    nbTools = None if imgSvgLayering else tools

    # omitting system_instruction because api rejects it on binary mask edits
    nbSysInstr = cntSysPrompt
    if hasMask:
        print("\t[info] omitting system_instruction for binary mask edit")
        nbSysInstr = None

    cfg = types.GenerateContentConfig(

      system_instruction = nbSysInstr,

      safety_settings = mySafety,

      # omitting temperature, top_p, top_k because nano banana 3 rejects them with HTTP 400
      max_output_tokens = 65536,

      # forcing IMAGE only prevents the model from falling back to text explanations
      response_modalities = ["IMAGE"],

      tools = nbTools,

      thinking_config=types.ThinkingConfig(
          thinking_level=thinkingLvl,
      ),

      image_config=types.ImageConfig(**imgCfgArgs),
    )
    # if image generation fails:
    imgDbg = False
    if imgDbg:
      cfg.response_modalities = ["TEXT", "IMAGE"]
      prt = types.Part.from_text(
          text= """Include a short comment before the image explaining your reasoning or any issues you had with this request."""
      )
      prts.append(prt)




  rsp = ""
  imgIdx     = 0
  outImgDims = []

  lastPromptFb   = None
  lastFinishRsn  = None
  lastFinishMsg  = None
  lastSafetyRtgs = None
  thoughtBuf     = []

  # ensuring unified output directory for generated images exists
  imgDir = dirChat / "extracted_images"

  try:

    # split history
    history = cnts[:-1]
    latest_message_parts = cnts[-1].parts


    # logging ttft and generation latency
    tApi     = time.perf_counter()
    gotChunk = False
    gotOut   = False
    print(f"\t[timing] sending stream request to {mdl} (prep {tApi - t0:.2f}s)...")

    chat = client.chats.create(
        model=mdl,
        config=cfg,
        history=history
    )

    usg = None # usage stats

    # latest message - stream through chat session
    for chunk in chat.send_message_stream(latest_message_parts):

      if not gotChunk:
          gotChunk = True
          # same as first output token
          # print(f"\t[timing] first stream chunk: {time.perf_counter() - tApi:.2f}s")

      if hasattr(chunk, "usage_metadata") and chunk.usage_metadata:
          usg = chunk.usage_metadata

      # capturing prompt-level block metadata
      pFb = getattr(chunk, "prompt_feedback", None)
      if pFb and (getattr(pFb, "block_reason", None) or getattr(pFb, "safety_ratings", None)):
          lastPromptFb = pFb

      # capturing candidate finish reason and safety ratings before empty-parts check
      if chunk.candidates:
          cand0 = chunk.candidates[0]
          fRsn  = getattr(cand0, "finish_reason", None)
          fMsg  = getattr(cand0, "finish_message", None)
          sRtgs = getattr(cand0, "safety_ratings", None)
          if fRsn:
              lastFinishRsn = fRsn
          if fMsg:
              lastFinishMsg = fMsg
          if sRtgs:
              lastSafetyRtgs = sRtgs

      if not chunk.candidates or not chunk.candidates[0].content or not chunk.candidates[0].content.parts:
          fRsnStr = str(lastFinishRsn or "")
          if fRsnStr and "STOP" not in fRsnStr:
              print(f"\n[warn] empty chunk | finish_reason={lastFinishRsn} | finish_message={lastFinishMsg}")
          elif lastPromptFb and getattr(lastPromptFb, "block_reason", None):
              print(f"\n[warn] empty chunk | prompt_block_reason={lastPromptFb.block_reason}")
          else:
              print("not chunk.candidates, chunk.candidates[0].content, chunk.candidates[0].content.parts")
          continue


      # text extraction
      for idx1, part in enumerate(chunk.candidates[0].content.parts):
          # skipping intermediate thought parts to prevent saving draft images as final output
          if getattr(part, "thought", False):
              if hasattr(part, "text") and part.text:
                  thoughtBuf.append(part.text)
              continue

          # extracting text directly from the part avoids the SDK warning triggered by chunk.text
          if   hasattr(part, "text") and part.text:
              if not gotOut:
                  gotOut = True
                  # logging first visible output token
                  print(f"\t[timing] first output token (ttft): {time.perf_counter() - tApi:.2f}s")
              # flag unexpected text responses during image generation tasks
              if isNanoBanana:
                  print(f"\n[ERROR] API returned text instead of image: {part.text}")
              rsp += part.text
              print(part.text, end="")



          # legacy inline_data where bytes are embedded directly
          elif hasattr(part, "inline_data") and part.inline_data and part.inline_data.data:
              imgDir.mkdir(parents=True, exist_ok=True)
              ext  = extFromMime(part.inline_data.mime_type)
              core = f"output_{imgIdx:02}_{str(imgSize).lower()}" if isNanoBanana else f"output_{imgIdx:02}_{int(modelTemp*100):03}degr"
              cntr = 0
              while True:
                  outPth = imgDir / f"{core}_{cntr:02}{ext}"
                  if outPth.exists():
                    cntr += 1
                  else:
                    break
              outPth.write_bytes(part.inline_data.data)
              outImgDims.append(getImgDim(part.inline_data.data))
              print(f"\nimage saved: {outPth}")
              imgIdx += 1



          # handle new file_data where images are exposed as files in the response
          elif hasattr(part, "file_data") and part.file_data and part.file_data.file_uri:
              imgDir.mkdir(parents=True, exist_ok=True)
              ext  = extFromMime(getattr(part.file_data, "mime_type", None))
              core = f"output_{imgIdx:02}_{str(imgSize).lower()}" if isNanoBanana else f"output_{imgIdx:02}_{int(modelTemp*100):03}degr"
              cntr = 0
              while True:
                  outPth = imgDir / f"{core}_{cntr:02}{ext}"
                  if outPth.exists():
                    cntr += 1
                  else:
                    break
              try:
                  # download the actual bytes using the file_uri provided by the API
                  fileBytes = client.files.download(name=part.file_data.file_uri)
                  outPth.write_bytes(fileBytes)
                  outImgDims.append(getImgDim(fileBytes))
                  print(f"\nimage saved from file_data: {outPth}")
                  imgIdx += 1
              except Exception as exc:
                  stackTrace(exc)
                  print(f"[chat_completion] failed to download file_data {part.file_data.file_uri}")


          # debug unhandled parts to catch future API changes
          elif not hasattr(part, "text") or not part.text:
              print(f"\n[debug] unhandled part")
              part.thought_signature = None
              print(f"{part}")


      # extracting grounding metadata
      if hasattr(chunk.candidates[0], "grounding_metadata") and chunk.candidates[0].grounding_metadata:
          meta = chunk.candidates[0].grounding_metadata
          if hasattr(meta, "grounding_chunks") and meta.grounding_chunks:
            print("\nfound grounding sources")
            rsp += "\n\n## Grounding Sources\n"
            for idx1, gChunk in enumerate(meta.grounding_chunks):
              if hasattr(gChunk, "web") and gChunk.web and hasattr(gChunk.web, "uri"):
                rsp += f"\t{idx1}: {gChunk.web.uri}\n"


    print(f"\n\t[timing] stream finished: {time.perf_counter() - tApi:.2f}s (total genCC: {time.perf_counter() - t0:.2f}s)")

    # token & caching breakdown AFTER the loop finishes
    billing(usg, mdl, cntInpImgs, outImgDims)
    # print(final_usage)  #  raw object


  except errors.APIError as exc:
      print(f"\nchat_completion API ERROR")
      print(f"Code: {exc.code} | Message: {exc.message}")
      if exc.details:
          print(f"Details: {exc.details}")
      rsp = f"Error: API Request Failed. Code {exc.code}"
  except httpx.RequestError as exc:
      print(f"\nchat_completion NETWORK ERROR")
      print(f"Type: {type(exc).__name__} | Details: {str(exc)}")
      print("Check your network, VPN, or ensure Client configuration (like vertexai=True) matches your environment.")
      rsp = f"Error: Network Request Failed. {type(exc).__name__}"
  except Exception as exc:
      stackTrace(exc)
      print("\nchat_completion general error")
      print("req-x.md file perhaps empty, or an unexpected SDK parsing error occurred.")
      rsp = "Error: Unexpected script exception."

  # alert if the image generation task completed without producing any images
  if isNanoBanana and imgIdx == 0:
      print("\n[ERROR] No image was returned by the API. The model failed to generate an image.")


  if rsp != "":
    pthMd = dirChat / nextRsp
    with (pthMd).open("w", encoding="utf-8") as f:
      f.write(rsp)

    blocks = embeddedBlocks(pthMd)
    print(f" found {len(blocks)} blocks")
    if len(blocks)>0:
      blocksStore(blocks, dirChat / f"extracted_blocks_{pthMd.stem}")



    if rspFormat == "application/json":
      pthX = Path(dirChat / nextRsp)
      pthX = pthX.with_suffix(".json")
      with pthX.open("w", encoding="utf-8") as f:
        f.write(rsp)
      openInVsCode(pthX)
    else:
      openInVsCode(dirChat / nextRsp)


  return rsp
