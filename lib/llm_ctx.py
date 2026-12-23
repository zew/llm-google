import re
import sys
from   pathlib import Path

from   markitdown import MarkItDown

from   lib.util       import stackTrace
from   lib.filesystem import dirArchive, chaffDirName
from   lib.llm_img    import collectImgFiles


def parseReqFrontmatter(txt):

    # extracting allowlisted yaml frontmatter overrides and stripping block from prompt text
    meta    = {}
    fmMatch = re.match(r"^---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", txt, re.DOTALL)
    if not fmMatch:
        return meta, txt

    fmBody   = fmMatch.group(1)
    cleanTxt = txt[fmMatch.end():].strip()

    allowStr   = {"thinking_level", "model", "parent", "parent_interaction_id"}
    allowFloat = {"temperature"}
    allowBool  = {"grounding", "use_url_context"}

    for idx1, ln in enumerate(fmBody.splitlines()):
        stripped = ln.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m = re.match(r"^([a-zA-Z0-9_]+)\s*:\s*(.+?)\s*$", stripped)
        if not m:
            continue

        key = m.group(1).strip()
        raw = m.group(2).strip()

        # stripping optional inline comment and surrounding quotes
        if "#" in raw and not (raw.startswith('"') or raw.startswith("'")):
            raw = raw.split("#", 1)[0].strip()
        raw = raw.strip("\"'")

        if key in allowStr:
            meta[key] = raw
        elif key in allowFloat:
            try:
                meta[key] = float(raw)
            except Exception as exc:
                stackTrace(exc)
                print(f"[llm_ctx] invalid float for frontmatter key '{key}': {raw}")
        elif key in allowBool:
            low = raw.lower()
            if low in ["true", "1", "yes"]:
                meta[key] = True
            elif low in ["false", "0", "no"]:
                meta[key] = False
            else:
                print(f"[llm_ctx] invalid bool for frontmatter key '{key}': {raw}")

    return meta, cleanTxt


def loadArchiveContext(configSet):

    arcCtx   = ""
    arcChats = []

    try:
        arcDir = dirArchive / configSet
        if arcDir.exists():
            for idx1, childDir in enumerate(arcDir.iterdir()):
                # skipping direct children files (summaries), only processing directories
                if not childDir.is_dir():
                    continue
                # skipping chaff subfolder containing non-pinned chats
                if childDir.name == chaffDirName:
                    continue

                def numericKey(pth):
                    # extracting numeric sequence with optional hyphens and leading zeros
                    match = re.search(r"(?:req|rsp)-?(\d+)", pth.stem, re.IGNORECASE)
                    if match:
                        return int(match.group(1))
                    return 0

                mdFiles.sort(key=numericKey)

                for idx2, mdFile in enumerate(mdFiles):
                    if mdFile.name.endswith(".thoughts.md"):
                        continue
                    mdTxt = mdFile.read_text(encoding="utf-8").strip()
                    if mdTxt != "":
                        mds.append(f"File: {mdFile.name}\n{mdTxt}")

                if len(mds) > 0:
                    # wrapping each archived chat in xml tags to isolate historical sessions
                    joinedMds = "\n---\n".join(mds)
                    arcChats.append(f"<archived_chat directory=\"{childDir.name}\">\n{joinedMds}\n</archived_chat>")

            if len(arcChats) > 0:
                # wrapping entire archive block to isolate it from current request
                print("\t  loading full context")
                joinedChats = "\n\n".join(arcChats)
                arcCtx      = f"<archived_context>\nThe following are previous, resolved chat sessions for context:\n\n{joinedChats}\n</archived_context>\n\n"

    except Exception as exc:
        stackTrace(exc)
        print("[llm_ctx] failed to load archive context")

    return arcCtx, len(arcChats)


def checkStrayFiles(dirChat: Path, dirContext: Path):

    # warning about stray files or directories still in dirChat instead of dirContext
    strayItems = []
    for idx1, pthItem in enumerate(dirChat.iterdir()):
        if pthItem.is_dir():
            if pthItem.name in ["context", "turns", "extracted_images"] or pthItem.name.startswith("extracted_blocks_"):
                continue
            strayItems.append(pthItem.name + "/")
        elif pthItem.is_file():
            if pthItem.name in ["set.cfg", ".cache.cfg"]:
                continue
            if pthItem.suffix.lower() in [".png", ".jpg", ".jpeg"]:
                continue
            if re.match(r"^(?:req|rsp)-?\d+(?:\.thoughts)?\.(?:md|json)$", pthItem.name, re.IGNORECASE):
                continue
            strayItems.append(pthItem.name)

    if len(strayItems) > 0:
        print(f"stray files in '{dirChat}' that belong into '{dirContext}':")
        for idx1, sItem in enumerate(strayItems):
            print(f"\t   - {sItem}")
        print(f"move into {dirContext}")
        sys.exit(-1)


def collectContext(dirChat: Path, pthCurReq: Path, isNanoBanana, isTurn2Plus, imgSize, maxUploadKb):

    # nano banana turn 2+ - skipping turn-1 re-upload, attaching optional per-turn images from turns/<req-stem>/
    if isNanoBanana and isTurn2Plus:
        dirTurn = dirChat / "turns" / pthCurReq.stem
        if dirTurn.exists() and dirTurn.is_dir():
            print(f"\t  [nano_banana] turn 2+: scanning {dirTurn.relative_to(dirChat)} ...")
            turnFiles, turnSize, turnImgs, turnHasMask = collectImgFiles(dirTurn, dirChat, imgSize)
            if turnSize > maxUploadKb * 1024:
                print(f"[llm_ctx] turn upload size {turnSize/1024:5.1f} kB exceeds {maxUploadKb} kB limit. Exiting.")
                sys.exit(-1)
            print(f"\t  [nano_banana] turn 2+: sending {pthCurReq.name} + {len(turnFiles)} image(s) ({turnSize/1024:5.1f} kB) with previous_interaction_id")
            return turnFiles, turnImgs, turnHasMask
        else:
            print(f"\t  [nano_banana] turn 2+: sending only {pthCurReq.name} text with previous_interaction_id")
            return [], 0, False

    print("\tadding  ? files context, code, images to recent message ...")

    dynFileSize    = 0
    filesToProcess = []

    dirContext = dirChat / "context"
    dirContext.mkdir(parents=True, exist_ok=True)

    checkStrayFiles(dirChat, dirContext)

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
        for idx1, tp in enumerate(fileTypesTextAndCode):
            matchedFiles = list(dirContext.rglob(tp[1]))
            for idx2, pthF in enumerate(matchedFiles):

                # skipping output directories to prevent recursive feedback loops
                if "extracted_blocks_" in str(pthF):
                    print(f"\t  {tp[0]:10} skipping {pthF.relative_to(dirContext)}")
                    continue
                if "extracted_images" in str(pthF):
                    print(f"\t  {tp[0]:10} skipping {pthF.relative_to(dirContext)}")
                    continue

                # skipping local image helper scripts
                if pthF.name in ["to-jpg.py", "to-jpg-with-size.py"]:
                    print(f"\t  {tp[0]:10} skipping {pthF.relative_to(dirContext)}")
                    continue

                sz = pthF.stat().st_size
                dynFileSize += sz
                filesToProcess.append({
                    "category": "code",
                    "path":     pthF,
                    "lang":     tp[0],
                    "size":     sz,
                })
                pthRel = pthF.relative_to(dirContext)
                print(f"\t  {tp[0]:10} {str(pthRel):26} {sz/1024:5.1f} kB")
    except Exception as exc:
        stackTrace(exc)
        print("[llm_ctx] failed to collect coding files")

    # binary documents - PDFs, Microsoft Office
    try:
        # converting office formats to markdown because api does not ingest them directly
        uploadAsMarkdown = [
            [ "Microsoft Word"       , "*.docx"   , "application/vnd.openxmlformats-officedocument.wordprocessingml.document"     ],
            [ "Microsoft Powerpoint" , "*.pptx"   , "application/vnd.openxmlformats-officedocument.presentationml.presentation"   ],
            [ "Microsoft Excel"      , "*.xlsx"   , "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"           ],
        ]
        for idx1, tp in enumerate(uploadAsMarkdown):
            mdConverter  = MarkItDown()
            matchedFiles = list(dirContext.rglob(tp[1]))
            for idx2, pthF in enumerate(matchedFiles):
                res   = mdConverter.convert(str(pthF))
                mdCnt = res.text_content
                sz    = len(mdCnt.encode("utf-8"))
                dynFileSize += sz
                filesToProcess.append({
                    "category": "code",
                    "path":     pthF,
                    "lang":     "Markdown",
                    "size":     sz,
                    "content":  mdCnt,
                })
                pthRel = pthF.relative_to(dirContext)
                print(f"\t  {tp[0]:10} {str(pthRel):26} {sz/1024:5.1f} kB (markitdown)")

        uploadAsBinary = [
            [ "PDF"                  , "*.pdf"    , "application/pdf"                                                             ],
        ]
        for idx1, tp in enumerate(uploadAsBinary):
            matchedFiles = list(dirContext.rglob(tp[1]))
            for idx2, pthF in enumerate(matchedFiles):
                sz = pthF.stat().st_size
                dynFileSize += sz
                filesToProcess.append({
                    "category": "context",
                    "path":     pthF,
                    "mime":     tp[2],
                    "lang":     tp[0],
                    "size":     sz,
                })
                pthRel = pthF.relative_to(dirContext)
                print(f"\t  {tp[0]:10} {str(pthRel):26} {sz/1024:5.1f} kB")

    except Exception as exc:
        stackTrace(exc)
        print("[llm_ctx] failed to collect binary files in dir context")

    # collecting image files recursively, pairing [filename]-mask.png, excluding turns/
    imgFiles, imgSizeBytes, cntInpImgs, hasMask = collectImgFiles(
        dirChat,
        dirChat,
        imgSize,
        excludeDirs={"turns"},
    )
    filesToProcess.extend(imgFiles)
    dynFileSize += imgSizeBytes

    print(f"\tadding {len(filesToProcess):2} files context, code, images - {dynFileSize/1024:5.1f} kB")
    if dynFileSize > maxUploadKb * 1024:
        print(f"[llm_ctx] total filesize {dynFileSize/1024:5.1f} kB exceeds {maxUploadKb} kB limit. Exiting.")
        sys.exit(-1)

    return filesToProcess, cntInpImgs, hasMask