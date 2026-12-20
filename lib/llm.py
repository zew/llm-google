import time

tImports = time.perf_counter()

import json
import os
from   pathlib  import Path
import re
import sys


from   google import genai


from   lib.util             import stackTrace
from   lib.filesystem       import dirConfigs
from   lib.filesystem       import createNewReq, openInVsCode

from   lib.llm_ctx          import collectContext, loadArchiveContext, parseReqFrontmatter
from   lib.llm_chat         import runChatStream
from   lib.llm_interactions import runInteractions
from   lib.llm_rsp          import blocksStore, embeddedBlocks




print(f"imports2 {time.perf_counter() - tImports:.1f}s")





def billing(usg, mdl, cntInpImgs=0, outImgDims=None):

    # defining standard per-million token rates without promotional discounts
    prices = {
        "gemini-4-hydrogen": [
            [ "prompt_token_count",       1.50, "prompt / input"  ],
            [ "thoughts_token_count",     7.50, "thinking"        ],
            [ "candidates_token_count",   7.50, "response / output" ],
        ],
        "gemini-4-neon": [
            [ "prompt_token_count",       3.00, "prompt / input"  ],
            [ "thoughts_token_count",    15.00, "thinking"        ],
            [ "candidates_token_count",  15.00, "response / output" ],
        ],
        "gemini-4-carbon": [
            [ "prompt_token_count",       4.00, "prompt / input"  ],
            [ "thoughts_token_count",    20.00, "thinking"        ],
            [ "candidates_token_count",  20.00, "response / output" ],
        ],

        # billing output images via api token representation
        #       2000 tokens for    4k img
        #       1120 tokens for 1k/2k img,
        #              at $120/1m
        #    = $0.24  per img
        #    = $0.134 per img or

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
    cfgMdl = prices.get(mdl, list(prices)[1] )

    # mapping generateContent usage attributes to interactions api usage attributes
    altAttrs = {
        "prompt_token_count":     "total_input_tokens",
        "thoughts_token_count":   "total_thought_tokens",
        "candidates_token_count": "total_output_tokens",
    }

    print(f"\t {' ':24} Tokens     Cost")

    cntTotal  = 0
    costTotal = 0.0

    for idx1, row in enumerate(cfgMdl):
        attrName = row[0]
        costPerM = row[1]
        lbl      = row[2]

        cntTok = getattr(usg, attrName, None)
        if cntTok is None and attrName in altAttrs:
            cntTok = getattr(usg, altAttrs[attrName], 0)
        cntTok = cntTok or 0

        # skipping empty token categories
        if cntTok == 0:
            continue

        # computing cost from per-million rate and accumulating totals
        cntK       =  cntTok / 1000.0
        cost       = (cntTok / 1000000.0) * costPerM
        cntTotal  += cntTok
        costTotal += cost

        imgInfo = ""

        # input image count and per-image token average when images were uploaded
        if attrName == "prompt_token_count" and cntInpImgs > 0:
            cntImgTok = 0
            details = getattr(usg, "prompt_tokens_details", None) or getattr(usg, "input_tokens_by_modality", None)
            if details:
                for idx2, dtl in enumerate(details):
                    if "IMAGE" in str( getattr(dtl, "modality", "") ).upper():
                        cntImgTok += (getattr(dtl, "token_count", None) or getattr(dtl, "tokens", 0) or 0)
            if cntImgTok == 0:
                cntImgTok = cntInpImgs * 1120
            perImgK   = (cntImgTok / cntInpImgs) / 1000.0
            imgInfo = f"   - {cntInpImgs} imgs á {perImgK:.1f} k"

        # generated image count and pixel dimensions when output images exist
        if attrName == "candidates_token_count" and outImgDims and len(outImgDims) > 0:
            cntOut    = len(outImgDims)
            sfx       = "imgs" if cntOut > 1 else "img"
            imgInfo = f"   - for {cntOut} x {outImgDims[0]} {sfx}"

        print(f"\t {lbl + ':':24} {cntK:6.1f}k    ${cost:4.2f}{imgInfo}")

    cntTotalK = cntTotal / 1000.0
    print(f"\t {'Total Tokens:':24} {cntTotalK:6.1f}k    ${costTotal:4.2f}")





def genCC(dirChat: Path, fileSeq: list, nextReq, nextRsp, configSet, isFullCtx=False, isGrounding=False):

  t0 = time.perf_counter()

  isNanoBanana = False
  mdl          = "gemini-4-neon"
  #  gemini-4-neon      0.0  -  2.0
  #  coding:            0.0  -  0.1
  #  creative work -   >0.7+

  modelTemp    = 0.05
  rspFormat    = "text/plain"  # or None,  application/json


  if (dirChat / "set.cfg").exists():
      configSet = (dirChat / "set.cfg").read_text(encoding="utf-8")
  else:
      (dirChat / "set.cfg").write_text(configSet, encoding="utf-8")

  # creating next request markdown and opening editor when awaiting new user prompt
  if (len(fileSeq) % 2) == 0:
      createNewReq(dirChat, nextReq)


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
  cfg.update(cfgProf)


  isTurn1     = (len(fileSeq) == 1)
  isTurn2Plus = (len(fileSeq) > 1)

  isNanoBanana  = cfg.get("is_nano_banana", isNanoBanana)
  mdl           = cfg.get("model", mdl)
  modelTemp     = cfg.get("temperature", modelTemp)
  rspFormat     = cfg.get("response_format", rspFormat)

  # applying optional turn-1 thinking level override before falling back to turn 2+ default
  if isTurn1 and cfg.get("thinking_level_first"):
      thinkingLvl = cfg.get("thinking_level_first")
  else:
      thinkingLvl = cfg.get("thinking_level", "MEDIUM")

  # strictly enforcing "grounding" key to match CLI argument and eliminate legacy fallbacks
  useGrounding   = cfg.get("grounding",        False)
  useUrlContext  = cfg.get("use_url_context",  False)
  useFullContext = cfg.get("use_full_context", False)

  maxUploadKb    = cfg.get("max_upload_kb",    512)

  # nano banana image parameters from config
  imgSize        = cfg.get("image_size",             "2K")
  imgAspectRatio = cfg.get("image_aspect_ratio",     None)
  imgBackground  = cfg.get("image_background",       "AUTO")
  imgSvgLayering = cfg.get("image_svg_layering",     False)
  imgOutMime     = cfg.get("image_output_mime_type", "image/png")

  compactResponses = cfg.get("compact_responses", True)
  compactExceptN   = cfg.get("compact_except_n",  1)     # last x responses remain - others are cleansed

  # overriding config with cli flags
  if isGrounding:
      useGrounding = True
  if useFullContext:
      isFullCtx    = True

  # parsing per-turn frontmatter overrides from current req-xx.md
  pthCurReq  = fileSeq[-1]
  reqMeta, _ = parseReqFrontmatter(pthCurReq.read_text(encoding="utf-8"))
  if "thinking_level" in reqMeta:
      thinkingLvl = reqMeta["thinking_level"]
  if "temperature" in reqMeta:
      modelTemp = reqMeta["temperature"]
  if "model" in reqMeta:
      mdl = reqMeta["model"]
  if "grounding" in reqMeta:
      useGrounding = reqMeta["grounding"]
  if "use_url_context" in reqMeta:
      useUrlContext = reqMeta["use_url_context"]

  if len(reqMeta) > 0:
      print(f"\t  frontmatter        {reqMeta} (from {pthCurReq.name})")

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
      print(f"\t  img_size           {imgSize}")
      print(f"\t  img_aspect_ratio   {imgAspectRatio}")
      print(f"\t  img_background     {imgBackground}")
      print(f"\t  img_svg_layering   {imgSvgLayering}")
      print(f"\t  img_output_mime    {imgOutMime}")

  # system prompt
  fnSysPrompt  = fnCfg.with_suffix(".md")
  pthSysPrompt = dirConfigs / fnSysPrompt
  if not pthSysPrompt.exists():
      print(f"system prompt file {pthSysPrompt} does not exist.")
      sys.exit(-1)
  cntSysPrompt = pthSysPrompt.read_text(encoding="utf-8")
  dbg  = cntSysPrompt.replace('\n', ' ', -1)
  dbg  = re.sub(r'\s+', ' ', dbg)  # condense spaces
  dbg1 = dbg[    :120]
  dbg2 = dbg[ 120:240]
  dbg3 = dbg[ 240:360]

  print(f"\t{str(fnCfg).lower()+'.md':8} {dbg1}")
  print(f"\t         {dbg2}")
  print(f"\t         {dbg3}")
  print(f"\t{str(fnCfg).lower()+'.md':12} size                       {len(cntSysPrompt)/1024:5.1f} kB")


  # collecting archive context and turn attachments via neutral context layer
  arcCtx      = ""
  cntArcChats = 0
  if isFullCtx and not isNanoBanana:
      arcCtx, cntArcChats = loadArchiveContext(configSet)

  filesToProcess, cntInpImgs, hasMask = collectContext(
      dirChat, pthCurReq, isNanoBanana, isTurn2Plus, imgSize, maxUploadKb,
  )


  tCli = time.perf_counter()
  print("\tcreating client...", end=" ")
  client = genai.Client(
      # Vertex AI in Express mode - GCP invoicing
      # `interaction_id` TTL only 7 days for EU data protection
      enterprise=True,
      api_key=os.environ.get("GOOGLE_CLOUD_API_KEY"),

      # AI Studio Paid Tier with `GEMINI_API_KEY` without `enterprise=True`)
      #    55 days TTL
  )
  print(f"done ({time.perf_counter() - tCli:.2f}s)")


  cfgRun = {
      "model":                  mdl,
      "temperature":            modelTemp,
      "response_format":        rspFormat,
      "thinking_level":         thinkingLvl,
      "grounding":              useGrounding,
      "use_url_context":        useUrlContext,
      "image_size":             imgSize,
      "image_aspect_ratio":     imgAspectRatio,
      "image_background":       imgBackground,
      "image_svg_layering":     imgSvgLayering,
      "image_output_mime_type": imgOutMime,
      "compact_responses":      compactResponses,
      "compact_except_n":       compactExceptN,
      "req_meta":               reqMeta,
  }

  # dispatching once to engine-specific implementation
  if isNanoBanana:
      res = runInteractions(
          client, dirChat, fileSeq, cfgRun, cntSysPrompt,
          filesToProcess, cntInpImgs, hasMask, t0,
      )
  else:
      res = runChatStream(
          client, dirChat, fileSeq, cfgRun, cntSysPrompt,
          arcCtx, cntArcChats, filesToProcess, cntInpImgs, t0,
      )


  rsp        = res["rsp"]
  thoughtBuf = res["thoughts"]
  usg        = res["usg"]
  cntInpImgs = res["cntInpImgs"]
  outImgDims = res["outImgDims"]

  billing(usg, mdl, cntInpImgs, outImgDims)

  # storing extracted reasoning summaries in separate sidecar file to keep rsp-xx.md clean
  if len(thoughtBuf) > 0:
      pthThoughts = (dirChat / nextRsp).with_name(f"{Path(nextRsp).stem}.thoughts.md")
      pthThoughts.write_text("\n\n".join(thoughtBuf), encoding="utf-8")
      print(f"\tthoughts saved: {pthThoughts}")

  if rsp != "":
      pthMd = dirChat / nextRsp
      with pthMd.open("w", encoding="utf-8") as f:
          f.write(rsp)

      blocks = embeddedBlocks(pthMd)
      print(f" found {len(blocks)} embedded blocks")
      if len(blocks) > 0:
          blocksStore(blocks, dirChat / f"extracted_blocks_{pthMd.stem}")

      if rspFormat == "application/json":
          pthX = Path(dirChat / nextRsp).with_suffix(".json")
          with pthX.open("w", encoding="utf-8") as f:
              f.write(rsp)
          openInVsCode(pthX)
      else:
          openInVsCode(dirChat / nextRsp)

  return rsp