from pathlib import Path
import re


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