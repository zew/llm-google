import time
from   pathlib import Path

import httpx
from   google.genai import types
from   google.genai import errors

from   lib.util    import stackTrace
from   lib.llm_ctx import parseReqFrontmatter
from   lib.llm_rsp import responseCompaction


def runChatStream(
        client, dirChat: Path, fileSeq: list, cfgRun: dict, cntSysPrompt: str,
        arcCtx: str, cntArcChats: int, filesToProcess: list, cntInpImgs: int, t0: float,
    ):

    mdl              = cfgRun["model"]
    modelTemp        = cfgRun["temperature"]
    rspFormat        = cfgRun["response_format"]
    thinkingLvl      = cfgRun["thinking_level"]
    useGrounding     = cfgRun["grounding"]
    useUrlContext    = cfgRun["use_url_context"]
    compactResponses = cfgRun["compact_responses"]
    compactExceptN   = cfgRun["compact_except_n"]

    if compactExceptN < 1:
        compactExceptList = set()
    else:
        uneven = []
        for idx1 in range(len(fileSeq)):
            if idx1 % 2 == 1:
                uneven.append(idx1)
        compactExceptList = set(uneven[-compactExceptN:])

    cnts           = []
    cntsSize       = len(cntSysPrompt)
    lastIdx        = len(fileSeq) - 1
    compactedBytes = 0

    for idx1, pthMarkdown in enumerate(fileSeq):

        txt = pthMarkdown.read_text(encoding="utf-8").strip()

        # stripping yaml frontmatter from all historical and current request files
        if idx1 % 2 == 0:
            _, txt = parseReqFrontmatter(txt)

        cntsSize += len(txt)

        if txt == "":
            print(f"  skipping empty file {pthMarkdown}")
            continue

        prts = []

        if idx1 == 0:
            # system prompt is injected at GenerateContentConfig(), not as cnts[0]
            if arcCtx != "":
                prts.append(
                    types.Part.from_text(
                        text=arcCtx
                    )
                )
                lenCtx = float(len(arcCtx))
                print(f"\tadding {cntArcChats} archived chats                {lenCtx/1024:5.1f} kB as context")

        if idx1 % 2 == 1 and compactResponses and (idx1 not in compactExceptList):
            org = len(txt)
            txt = responseCompaction(txt)
            compactedBytes += org - len(txt)

        prts.append(
            types.Part.from_text(
                text=txt
            )
        )

        # attaching files only to latest user request so model evaluates current file state
        if idx1 == lastIdx:
            try:
                for idx2, fObj in enumerate(filesToProcess):
                    pthF = fObj["path"]
                    cat  = fObj["category"]
                    lg   = fObj.get("lang", "")

                    if cat == "code":
                        if "content" in fObj:
                            fileCnt = fObj["content"]
                        else:
                            fileCnt = pthF.read_text(encoding="utf-8")
                        pthRel = pthF.relative_to(dirChat)
                        prts.append(
                            types.Part.from_text(
                                text=f"File `{pthRel}`:\n```{lg} \n{fileCnt}\n```\n"
                            )
                        )

                    elif cat == "context":
                        bts = pthF.read_bytes()
                        prts.append(
                            types.Part.from_bytes(
                                data=bts,
                                mime_type=fObj["mime"],
                            )
                        )

                    elif cat == "image":
                        bts = fObj["bytes"] if "bytes" in fObj else pthF.read_bytes()
                        prts.append(
                            types.Part.from_bytes(
                                data=bts,
                                mime_type=fObj["mime"],
                            )
                        )
            except Exception as exc:
                stackTrace(exc)
                print("[llm_chat] failed to append files to parts")

        # assigning role based on sequence index ("model" required by Gemini SDK)
        role = "user"
        if idx1 % 2 == 1:
            role = "model"

        el = types.Content(
            role=role,
            parts=prts,
        )
        cnts.append(el)

    print(f"\tmessages from this chat                 {cntsSize/1024:5.1f} kB")
    if compactedBytes > 0:
        print(f"\t  stripped old code blocks             -{compactedBytes/1024:5.1f} kB saved")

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

    noCensorship = [
        types.SafetySetting(
            category="HARM_CATEGORY_HATE_SPEECH",
            threshold="BLOCK_NONE",
        ),
        types.SafetySetting(
            category="HARM_CATEGORY_DANGEROUS_CONTENT",
            threshold="BLOCK_NONE",
        ),
        types.SafetySetting(
            category="HARM_CATEGORY_SEXUALLY_EXPLICIT",
            threshold="BLOCK_NONE",
        ),
        types.SafetySetting(
            category="HARM_CATEGORY_HARASSMENT",
            threshold="BLOCK_NONE",
        ),
    ]

    cache = None

    genCfg = types.GenerateContentConfig(
        system_instruction = cntSysPrompt,
        safety_settings    = noCensorship,
        temperature        = modelTemp,
        max_output_tokens  = 65535,
        response_mime_type = rspFormat,

        # passing None if empty to avoid API validation errors
        tools = tools,

        thinking_config = types.ThinkingConfig(
            thinking_level   = thinkingLvl,
            include_thoughts = True,
        ),

        # preventing model from cutting answers short - deprecated
        # presence_penalty  = 0.1,
        # frequency_penalty = 0.1,

        cached_content = cache.name if cache else None,
    )

    rsp            = ""
    usg            = None
    thoughtBuf     = []
    lastPromptFb   = None
    lastFinishRsn  = None
    lastFinishMsg  = None
    lastSafetyRtgs = None

    try:
        history          = cnts[:-1]
        latestMsgParts   = cnts[-1].parts

        tApi     = time.perf_counter()
        gotChunk = False
        gotOut   = False
        print(f"\ttiming sending stream request to {mdl} (prep {tApi - t0:.2f}s)...")

        chat = client.chats.create(
            model=mdl,
            config=genCfg,
            history=history,
        )

        for chunk in chat.send_message_stream(latestMsgParts):

            if not gotChunk:
                gotChunk = True
                # same as first output token
                # print(f"\ttiming first stream chunk: {time.perf_counter() - tApi:.2f}s")

            if hasattr(chunk, "usage_metadata") and chunk.usage_metadata:
                usg = chunk.usage_metadata

            # capturing prompt-level censorship metadata
            pFb = getattr(chunk, "prompt_feedback", None)
            if pFb and (getattr(pFb, "block_reason", None) or getattr(pFb, "safety_ratings", None)):
                lastPromptFb = pFb

            # capturing candidate finish reason and censorship safety ratings before empty-parts check
            if chunk.candidates:
                cand0 = chunk.candidates[0]
                fRsn  = getattr(cand0, "finish_reason",  None)
                fMsg  = getattr(cand0, "finish_message", None)
                sRtgs = getattr(cand0, "safety_ratings", None)
                if fRsn:
                    lastFinishRsn = fRsn
                if fMsg:
                    lastFinishMsg = fMsg
                if sRtgs:
                    lastSafetyRtgs = sRtgs

            # printing censorship diagnostics on empty chunks
            if not chunk.candidates or not chunk.candidates[0].content or not chunk.candidates[0].content.parts:
                fRsnStr = str(lastFinishRsn or "")
                if fRsnStr and "STOP" not in fRsnStr:
                    print(f"\n[warn] empty chunk | finish_reason={lastFinishRsn} | finish_message={lastFinishMsg}")
                elif lastPromptFb and getattr(lastPromptFb, "block_reason", None):
                    print(f"\n[warn] empty chunk | prompt_block_reason={lastPromptFb.block_reason}")
                else:
                    print("not chunk.candidates, chunk.candidates[0].content, chunk.candidates[0].content.parts")
                continue

            # extracting visible text and separating reasoning summaries into thoughtBuf
            for idx1, part in enumerate(chunk.candidates[0].content.parts):
                if getattr(part, "thought", False):
                    if hasattr(part, "text") and part.text:
                        thoughtBuf.append(part.text)
                    continue

                # extracting text directly from part avoids sdk warning triggered by chunk.text
                if hasattr(part, "text") and part.text:
                    if not gotOut:
                        gotOut = True
                        print(f"\ttiming first output token (ttft): {time.perf_counter() - tApi:.2f}s")
                    rsp += part.text
                    print(part.text, end="")

                elif not hasattr(part, "text") or not part.text:
                    print("\n[debug] unhandled part")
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

        print(f"\n\ttiming stream finished: {time.perf_counter() - tApi:.2f}s (total genCC: {time.perf_counter() - t0:.2f}s)")

    except errors.APIError as exc:
        print("\nchat_completion API ERROR")
        print(f"Code: {exc.code} | Message: {exc.message}")
        if exc.details:
            print(f"Details: {exc.details}")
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

    return {
        "rsp":        rsp,
        "thoughts":   thoughtBuf,
        "usg":        usg,
        "cntInpImgs": cntInpImgs,
        "outImgDims": [],
    }