import base64
import sys
import time
from   pathlib import Path

import httpx
from   google.genai import errors

from   lib.util    import stackTrace, ellipse
from   lib.llm_ctx import parseReqFrontmatter
from   lib.llm_img import buildNbInput, extFromMime, formatNbRspMd, getImgDim, parseInteractionId


def runInteractions(
        client, dirChat: Path, fileSeq: list, cfgRun: dict, cntSysPrompt: str,
        filesToProcess: list, cntInpImgs: int, hasMask: bool, t0: float,
    ):

    mdl            = cfgRun["model"]
    thinkingLvl    = cfgRun["thinking_level"]
    useGrounding   = cfgRun["grounding"]
    useUrlContext  = cfgRun["use_url_context"]
    imgSize        = cfgRun["image_size"]
    imgAspectRatio = cfgRun["image_aspect_ratio"]
    imgBackground  = cfgRun["image_background"]
    imgSvgLayering = cfgRun["image_svg_layering"]
    imgOutMime     = cfgRun["image_output_mime_type"]
    reqMeta        = cfgRun["req_meta"]

    pthCurReq = fileSeq[-1]
    rawTxt    = pthCurReq.read_text(encoding="utf-8").strip()
    _, txt    = parseReqFrontmatter(rawTxt)

    # resolving previous interaction_id for multi-turn server-side state
    prevInteractionId = None
    if len(fileSeq) > 1:
        if "parent_interaction_id" in reqMeta:
            prevInteractionId = reqMeta["parent_interaction_id"]
            print(f"\t  prev_interaction   {ellipse(prevInteractionId, 24)} (override in {pthCurReq.name})")
        elif "parent" in reqMeta:
            pthParent = dirChat / reqMeta["parent"]
            if pthParent.suffix == "":
                pthParent = pthParent.with_suffix(".md")
            prevInteractionId = parseInteractionId(pthParent)
            if prevInteractionId is None:
                print(f"[llm_interactions] missing interaction_id in parent '{pthParent.name}' (referenced by '{pthCurReq.name}').")
                sys.exit(-1)
            print(f"\t  prev_interaction   {ellipse(prevInteractionId, 24)} (branching from {pthParent.name} via {pthCurReq.name})")
        else:
            pthLastRsp        = fileSeq[-2]
            prevInteractionId = parseInteractionId(pthLastRsp)
            if prevInteractionId is None:
                print(f"[llm_interactions] missing interaction_id in YAML frontmatter of '{pthLastRsp.name}'.")
                print("Cannot chain multi-turn nano banana request without previous_interaction_id.")
                sys.exit(-1)
            print(f"\t  prev_interaction   {ellipse(prevInteractionId, 24)} (from {pthLastRsp.name})")

    nbInput = buildNbInput(txt, filesToProcess, dirChat)
    if len(nbInput) == 0:
        print("[llm_interactions] empty nano banana input; req file has no text or images.")
        sys.exit(-1)

    # enforcing png output when transparent background is requested
    if imgBackground == "TRANSPARENT" and imgOutMime != "image/png":
        print("\t[warn] transparent background requires image/png; overriding output_mime_type")
        imgOutMime = "image/png"

    # building interactions api lowercase safety_settings
    nbSafetySettings = [
        {
            "type":      "hate_speech",
            "threshold": "block_none",
        },
        {
            "type":      "dangerous_content",
            "threshold": "block_none",
        },
        {
            "type":      "sexually_explicit",
            "threshold": "block_none",
        },
        {
            "type":      "harassment",
            "threshold": "block_none",
        },
    ]

    # disabling tools for svg layering because api rejects grounding with SVG_LAYERING
    nbTools = None
    if not imgSvgLayering:
        if useGrounding:
            if nbTools is None:
                nbTools = []
            nbTools.append({"type": "google_search"})
        if useUrlContext:
            if nbTools is None:
                nbTools = []
            nbTools.append({"type": "url_context"})

    # omitting system_instruction because api rejects it on binary mask edits
    nbSysInstr = cntSysPrompt
    if hasMask:
        print("\t[info] omitting system_instruction for binary mask edit")
        nbSysInstr = None

    # enabling thinking_summaries (interactions api equivalent of include_thoughts)
    nbGenCfg = {
        "max_output_tokens":  65536,
        "thinking_level":     str(thinkingLvl).lower(),
        "thinking_summaries": "auto",
    }

    nbImgFmt = {
        "type":       "image",
        "image_size": imgSize,
        "mime_type":  imgOutMime,
        "background": str(imgBackground).lower(),
    }

    # omitting aspect_ratio when unset or when custom WIDTHxHEIGHT is specified
    if imgAspectRatio and ("x" not in str(imgSize).lower()):
        nbImgFmt["aspect_ratio"] = imgAspectRatio

    # enabling layered svg task only when explicitly configured
    if imgSvgLayering:
        if hasMask:
            print("[llm_interactions] binary mask editing cannot be combined with image_svg_layering.")
            sys.exit(-1)
        if prevInteractionId is not None:
            print("[llm_interactions] image_svg_layering is single-turn only and cannot chain previous_interaction_id.")
            sys.exit(-1)
        nbGenCfg["image_config"] = {"task": "svg_layering"}

    nbRspFmt = nbImgFmt

    # if image generation fails:
    imgDbg = False
    if imgDbg:
        nbRspFmt = [
            {"type": "text"},
            nbImgFmt,
        ]
        nbInput.append(
            {
                "type": "text",
                "text": """Include a short comment before the image explaining your reasoning or any issues you had with this request.""",
            }
        )

    rsp           = ""
    usg           = None
    imgIdx        = 0
    outImgDims    = []
    thoughtBuf    = []
    savedImgRels  = []
    nbTextBuf     = []
    groundingUrls = []

    imgDir = dirChat / "extracted_images"

    try:
        tApi    = time.perf_counter()
        turnLbl = "turn 2+ (chained)" if prevInteractionId else "turn 1"
        print(f"\ttiming sending interactions.create ({turnLbl}) to {mdl} (prep {tApi - t0:.2f}s)...")

        # assembling per-turn interactions.create kwargs (config not persisted server-side across turns)
        reqKwargs = {
            "model":             mdl,
            "input":             nbInput,
            "safety_settings":   nbSafetySettings,
            "generation_config": nbGenCfg,
            "response_format":   nbRspFmt,
        }
        if nbSysInstr is not None:
            reqKwargs["system_instruction"] = nbSysInstr
        if nbTools is not None:
            reqKwargs["tools"] = nbTools
        if prevInteractionId is not None:
            reqKwargs["previous_interaction_id"] = prevInteractionId

        intrAct       = client.interactions.create(**reqKwargs)
        interactionId = getattr(intrAct, "id", None)
        usg           = getattr(intrAct, "usage", None)

        print(f"\t  [nano_banana] interaction_id={ellipse(interactionId, 24)} | status={getattr(intrAct, 'status', None)}")

        steps = getattr(intrAct, "steps", None) or []
        for idx1, step in enumerate(steps):
            stepType = getattr(step, "type", "")

            # collecting thought summaries from reasoning steps
            if stepType == "thought":
                summaries = getattr(step, "summary", None) or []
                for idx2, blk in enumerate(summaries):
                    if getattr(blk, "type", "") == "text" and getattr(blk, "text", None):
                        thoughtBuf.append(blk.text)

            # extracting generated images, optional text, and url citations
            elif stepType == "model_output":
                contents = getattr(step, "content", None) or []
                for idx2, blk in enumerate(contents):
                    blkType = getattr(blk, "type", "")

                    if blkType == "image":
                        rawData = getattr(blk, "data", None)
                        rawUri  = getattr(blk, "uri",  None)
                        blkMime = getattr(blk, "mime_type", None) or imgOutMime
                        imgBts  = None
                        if rawData:
                            imgBts = rawData if isinstance(rawData, bytes) else base64.b64decode(rawData)
                        elif rawUri:
                            try:
                                imgBts = client.files.download(name=rawUri)
                            except Exception as exc:
                                stackTrace(exc)
                                print(f"[llm_interactions] failed to download interaction image {rawUri}")

                        if imgBts:
                            imgDir.mkdir(parents=True, exist_ok=True)
                            ext  = extFromMime(blkMime)
                            core = f"output_{imgIdx:02}_{str(imgSize).lower()}"
                            cntr = 0
                            while True:
                                outPth = imgDir / f"{core}_{cntr:02}{ext}"
                                if outPth.exists():
                                    cntr += 1
                                else:
                                    break
                            outPth.write_bytes(imgBts)
                            dimStr = getImgDim(imgBts)
                            outImgDims.append(dimStr)
                            savedImgRels.append((outPth.relative_to(dirChat), dimStr, blkMime))
                            print(f"\n\timage saved: {outPth}")
                            imgIdx += 1

                    elif blkType == "text":
                        blkTxt = getattr(blk, "text", None) or ""
                        if blkTxt:
                            if not imgDbg:
                                print(f"\n[ERROR] API returned text instead of image: {blkTxt}")
                            nbTextBuf.append(blkTxt)
                        anns = getattr(blk, "annotations", None) or []
                        for idx3, ann in enumerate(anns):
                            annUrl = getattr(ann, "url", None) or getattr(ann, "uri", None)
                            if annUrl and annUrl not in groundingUrls:
                                groundingUrls.append(annUrl)

                    else:
                        print(f"\n[debug] unhandled interaction content block type={blkType}")

            # collecting grounding urls from server-side search and url context steps
            elif stepType in ["google_search_result", "url_context_result"]:
                resList = getattr(step, "result", None) or getattr(step, "results", None) or []
                if not isinstance(resList, list):
                    resList = [resList]
                for idx2, resItem in enumerate(resList):
                    resUrl = getattr(resItem, "url", None) or getattr(resItem, "uri", None) or getattr(resItem, "retrieved_url", None)
                    if resUrl and resUrl not in groundingUrls:
                        groundingUrls.append(resUrl)

        # falling back to output_image convenience property if steps yielded no image blocks
        if imgIdx == 0:
            outImgObj = getattr(intrAct, "output_image", None)
            if outImgObj and getattr(outImgObj, "data", None):
                rawData = outImgObj.data
                imgBts  = rawData if isinstance(rawData, bytes) else base64.b64decode(rawData)
                blkMime = getattr(outImgObj, "mime_type", None) or imgOutMime
                imgDir.mkdir(parents=True, exist_ok=True)
                ext  = extFromMime(blkMime)
                core = f"output_{imgIdx:02}_{str(imgSize).lower()}"
                cntr = 0
                while True:
                    outPth = imgDir / f"{core}_{cntr:02}{ext}"
                    if outPth.exists():
                        cntr += 1
                    else:
                        break
                outPth.write_bytes(imgBts)
                dimStr = getImgDim(imgBts)
                outImgDims.append(dimStr)
                savedImgRels.append((outPth.relative_to(dirChat), dimStr, blkMime))
                print(f"\nimage saved: {outPth}")
                imgIdx += 1

        print(f"\n\ttiming interaction finished: {time.perf_counter() - tApi:.2f}s (total genCC: {time.perf_counter() - t0:.2f}s)")

        if len(steps) != 2:
            # if different than 2 steps
            #       step 0: type=thought
            #       step 1: type=model_output
            #         block 0: type=image
            print(f"\tdebugging output - {len(steps)} steps ")
            for idx1, step in enumerate(steps):
                stepType = getattr(step, "type", None)
                print(f"\t  step {idx1}: type={stepType}")
                contents = getattr(step, "content", None)
                if contents:
                    for idx2, blk in enumerate(contents):
                        blkType = getattr(blk, "type", None)
                        print(f"\t    block {idx2}: type={blkType}")
            print(" ")

        # writing structured local receipt with yaml frontmatter for rsp-0x.md
        if interactionId:
            rsp = formatNbRspMd(
                interactionId,
                mdl,
                imgSize,
                imgAspectRatio,
                thinkingLvl,
                savedImgRels,
                nbTextBuf,
                usg,
                groundingUrls,
                prevInteractionId=prevInteractionId,
            )

    except errors.APIError as exc:
        print("\nchat_completion API ERROR")
        print(f"Code: {exc.code} | Message: {exc.message}")
        if exc.details:
            print(f"Details: {exc.details}")
        # failing explicitly on expired server-side interaction state
        if prevInteractionId is not None and exc.code == 404:
            print(f"\n[ERROR] previous_interaction_id '{ellipse(prevInteractionId, 24)}' expired or not found (HTTP 404).")
            print("Vertex AI retains interaction state for 7 days. Start a fresh chat directory, optionally seeding Turn 1 with the latest image from extracted_images/.")
            sys.exit(-1)
        rsp = f"Error: API Request Failed. Code {exc.code}"
    except httpx.RequestError as exc:
        print("\nchat_completion NETWORK ERROR")
        print(f"Type: {type(exc).__name__} | Details: {str(exc)}")
        print("Check your network, VPN, or ensure Client configuration (like vertexai=True) matches your environment.")
        rsp = f"Error: Network Request Failed. {type(exc).__name__}"
    except Exception as exc:
        stackTrace(exc)
        print("\nchat_completion general error")
        print("req-x.md file perhaps empty, or an unexpected SDK parsing error occurred.")
        rsp = "Error: Unexpected script exception."

    # alerting if image generation task completed without producing any images
    if imgIdx == 0:
        print("\n[ERROR] No image was returned by the API. The model failed to generate an image.")

    return {
        "rsp":        rsp,
        "thoughts":   thoughtBuf,
        "usg":        usg,
        "cntInpImgs": cntInpImgs,
        "outImgDims": outImgDims,
    }