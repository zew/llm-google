import hashlib
import re
import shutil
from   pathlib import Path

from   lib.util       import stackTrace
from   lib.filesystem import dirData, dirCurrent, dirArchive, dirOrphans, chaffDirName


TURN_FILE_PATTERN = re.compile(r"^(req|rsp)-?(\d+)\.md$", re.IGNORECASE)


def collectChatDirs():
    # gathering chat directories from current and archive (pinned, chaff, legacy)
    found = []

    if dirCurrent.exists():
        for idx1, child in enumerate(dirCurrent.iterdir()):
            if child.is_dir() and not child.name.startswith("."):
                found.append(child)

    if dirArchive.exists():
        for idx1, child in enumerate(dirArchive.iterdir()):
            if not child.is_dir() or child.name.startswith("."):
                continue

            if re.match(r"^\d+", child.name):
                found.append(child)
                continue

            # scanning config subfolder for pinned chats and chaff subfolder
            for idx2, subChild in enumerate(child.iterdir()):
                if not subChild.is_dir() or subChild.name.startswith("."):
                    continue

                if subChild.name == chaffDirName:
                    for idx3, chaffChild in enumerate(subChild.iterdir()):
                        if chaffChild.is_dir() and not chaffChild.name.startswith("."):
                            found.append(chaffChild)
                else:
                    found.append(subChild)

    def sortKey(pth):
        try:
            return str(pth.relative_to(dirData))
        except Exception as exc:
            stackTrace(exc)
            print(f"[tool_check] failed resolving relative path for {pth}")
            return str(pth)

    found.sort(key=sortKey)
    return found


def isEmptyDirTree(pth: Path):
    # verifying subtree holds no files or symlinks
    try:
        for idx1, child in enumerate(pth.iterdir()):
            if child.is_symlink() or not child.is_dir():
                return False
            if not isEmptyDirTree(child):
                return False
    except Exception as exc:
        stackTrace(exc)
        print(f"[orphan] failed scanning subtree {pth}")
        return False

    return True



def isOrphanDir(pth: Path):
    # verifying dir holds only extracted_blocks* subdirs and empty dir trees
    try:
        for idx1, child in enumerate(pth.iterdir()):
            if child.is_symlink() or not child.is_dir():
                return False
            if child.name.startswith("extracted_blocks"):
                continue
            if not isEmptyDirTree(child):
                return False
    except Exception as exc:
        stackTrace(exc)
        print(f"[orphan] failed scanning {pth}")
        return False

    return True


def moveOrphanDirs(allDirs: list):
    # moving orphaned dirs to ../llm-chats/tmp-orphans
    keptDirs        = []
    cntMovedOrphans = 0

    for idx1, pth in enumerate(allDirs):
        if not isOrphanDir(pth):
            keptDirs.append(pth)
            continue

        try:
            relPth = pth.relative_to(dirData)
        except Exception as exc:
            stackTrace(exc)
            print(f"[orphan] failed resolving relative path for {pth}")
            relPth = Path(pth.name)

        # preserving relative structure under tmp-orphans to prevent name collisions
        dstPth = dirOrphans / relPth
        if dstPth.exists():
            # appending numeric suffix when target already exists in tmp-orphans
            cntSuffix = 1
            while True:
                candPth = dstPth.parent / f"{dstPth.name}_{cntSuffix}"
                if not candPth.exists():
                    dstPth = candPth
                    break
                cntSuffix += 1

        try:
            dstPth.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(pth), str(dstPth))
            cntMovedOrphans += 1
            print(f"[orphan] moved {pth} -> {dstPth}")
        except Exception as exc:
            stackTrace(exc)
            print(f"[orphan] failed moving {pth} -> {dstPth}")
            keptDirs.append(pth)

    return keptDirs, cntMovedOrphans


def padChatDirs(allDirs: list):
    # padding numeric prefixes below 3 digits with leading zeroes directly on disk
    updatedDirs   = []
    cntRenamedDir = 0
    cntRenamedMd  = 0

    for idx1, pth in enumerate(allDirs):
        match = re.match(r"^(\d+)(.*)$", pth.name)
        if not match:
            updatedDirs.append(pth)
            continue

        numStr = match.group(1)
        rest   = match.group(2)

        if len(numStr) >= 3:
            updatedDirs.append(pth)
            continue

        paddedStr = f"{int(numStr):03d}"
        newName   = f"{paddedStr}{rest}"
        newPth    = pth.parent / newName

        if newPth.exists():
            print(f"[pad] skipping {pth}: target {newPth} already exists")
            updatedDirs.append(pth)
            continue

        try:
            pth.rename(newPth)
            cntRenamedDir += 1
            print(f"[pad] renamed dir {pth.name} -> {newName} ({pth.parent})")
            updatedDirs.append(newPth)

            # padding matching sibling summary markdown files in same parent directory
            for idx2, mdFile in enumerate(pth.parent.glob(f"{numStr}-*.md")):
                mdRest   = mdFile.name[len(numStr):]
                newMdPth = pth.parent / f"{paddedStr}{mdRest}"
                if newMdPth.exists():
                    print(f"[pad] skipping summary {mdFile.name}: target {newMdPth.name} already exists")
                    continue
                try:
                    mdFile.rename(newMdPth)
                    cntRenamedMd += 1
                    print(f"[pad] renamed summary {mdFile.name} -> {newMdPth.name}")
                except Exception as exc:
                    stackTrace(exc)
                    print(f"[pad] failed renaming summary {mdFile}")
        except Exception as exc:
            stackTrace(exc)
            print(f"[pad] failed renaming dir {pth} -> {newPth}")
            updatedDirs.append(pth)

    def sortKey(pth):
        try:
            return str(pth.relative_to(dirData))
        except Exception as exc:
            stackTrace(exc)
            print(f"[tool_check] failed resolving relative path for {pth}")
            return str(pth)

    updatedDirs.sort(key=sortKey)
    return updatedDirs, cntRenamedDir, cntRenamedMd


def hashNormalized(txt: str):
    # normalizing line endings and outer whitespace before hashing
    norm = txt.replace("\r\n", "\n").strip()
    if norm == "":
        return ""
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def inspectChatDir(pth: Path):
    try:
        relStr = str(pth.relative_to(dirData))
    except Exception as exc:
        stackTrace(exc)
        print(f"[tool_check] failed computing relative path for {pth}")
        relStr = str(pth)

    missing = []
    if not (pth / "set.cfg").is_file():
        missing.append("set.cfg")

    # mapping turn number -> [reqHash, rspHash] (None=missing, ""=empty, hex=content)
    turnsRaw = {}

    try:
        for idx1, child in enumerate(pth.iterdir()):
            if not child.is_file():
                continue
            if child.suffix.lower() != ".md":
                continue
            if child.name.endswith(".thoughts.md"):
                continue

            match = TURN_FILE_PATTERN.match(child.name)
            if not match:
                continue

            kind    = match.group(1).lower()
            turnNum = int(match.group(2))

            if turnNum not in turnsRaw:
                turnsRaw[turnNum] = [None, None]

            try:
                rawTxt = child.read_text(encoding="utf-8", errors="replace")
                hVal   = hashNormalized(rawTxt)
            except Exception as exc:
                stackTrace(exc)
                print(f"[tool_check] failed reading {child}")
                hVal = ""

            if kind == "req":
                turnsRaw[turnNum][0] = hVal
            else:
                turnsRaw[turnNum][1] = hVal
    except Exception as exc:
        stackTrace(exc)
        print(f"[tool_check] failed scanning {pth}")

    # checking turn 1 presence across both req-01.md and legacy req1.md naming conventions
    hasReq1 = (1 in turnsRaw and turnsRaw[1][0] is not None)
    hasRsp1 = (1 in turnsRaw and turnsRaw[1][1] is not None)
    if not hasReq1:
        missing.append("req-01.md")
    if not hasRsp1:
        missing.append("rsp-01.md")

    turnNums      = sorted(turnsRaw.keys())
    turns         = {}
    sigItems      = []
    cntComplete   = 0
    cntIncomplete = 0

    for idx1, tNum in enumerate(turnNums):
        tpl = (turnsRaw[tNum][0], turnsRaw[tNum][1])
        turns[tNum] = tpl
        sigItems.append((tNum, tpl))
        if tpl[0] and tpl[1]:
            cntComplete += 1
        else:
            cntIncomplete += 1

    pair1         = turns.get(1)
    hasValidPair1 = bool(pair1 is not None and pair1[0] and pair1[1])

    return {
        "path":          pth,
        "rel":           relStr,
        "missing":       missing,
        "turns":         turns,
        "turnNums":      turnNums,
        "cntComplete":   cntComplete,
        "cntIncomplete": cntIncomplete,
        "pair1":         pair1,
        "hasValidPair1": hasValidPair1,
        "fullSig":       tuple(sigItems),
    }


def describeDiffTurn(turnNum: int, tplA, tplB):
    reqSame = (tplA[0] == tplB[0])
    rspSame = (tplA[1] == tplB[1])

    if not reqSame and not rspSame:
        return f"{turnNum:02d}(req+rsp)"
    if not reqSame:
        return f"{turnNum:02d}(req)"
    return f"{turnNum:02d}(rsp)"


def describeSoloTurn(turnNum: int, tpl):
    if tpl[0] is not None and tpl[1] is not None:
        return f"{turnNum:02d}"
    if tpl[0] is not None:
        return f"{turnNum:02d}(req only)"
    return f"{turnNum:02d}(rsp only)"


def formatGroupLabel(grp: list):
    rels = []
    for idx1, rec in enumerate(grp):
        rels.append(rec["rel"])
    return ", ".join(rels)


def checkChats():
    allDirs = collectChatDirs()
    # isolating orphaned extracted_blocks-only dirs before padding and scanning
    allDirs, cntMovedOrphans = moveOrphanDirs(allDirs)
    allDirs, cntRenamedDir, cntRenamedMd = padChatDirs(allDirs)
    cntTotal = len(allDirs)

    print(f"[check] scanning {cntTotal} chat directories...")

    records      = []
    missingRecs  = []
    pair1Buckets = {}

    for idx1, pth in enumerate(allDirs):
        if idx1 % 100 == 0:
            print(f"\t{idx1:3} of {pth.name} of allDirs")

        rec = inspectChatDir(pth)
        records.append(rec)

        if len(rec["missing"]) > 0:
            missingRecs.append(rec)

        # bucketing by pair 1 hash to locate exact and prefix-identical chats in linear time
        if rec["hasValidPair1"]:
            key1 = rec["pair1"]
            if key1 not in pair1Buckets:
                pair1Buckets[key1] = []
            pair1Buckets[key1].append(rec)

    # --- 1. missing required files ---
    print("\n=== Missing required files (set.cfg / req-01.md / rsp-01.md) ===")
    if len(missingRecs) == 0:
        print("  none")
    else:
        for idx1, rec in enumerate(missingRecs):
            missStr = ", ".join(rec["missing"])
            print(f"  {rec['rel']:48} missing: {missStr}")

    # --- 2 & 3. identical and partially identical req/rsp pairs ---
    fullIdenticalGroups = []
    partialMatches      = []

    for idx1, key1 in enumerate(pair1Buckets):
        bucket = pair1Buckets[key1]
        if len(bucket) < 2:
            continue

        # grouping exact matches sharing identical full turn signatures
        byFullSig = {}
        sigOrder  = []
        for idx2, rec in enumerate(bucket):
            sig = rec["fullSig"]
            if sig not in byFullSig:
                byFullSig[sig] = []
                sigOrder.append(sig)
            byFullSig[sig].append(rec)

        for idx2, sig in enumerate(sigOrder):
            grp = byFullSig[sig]
            if len(grp) >= 2:
                fullIdenticalGroups.append(grp)

        # comparing distinct signature groups sharing pair 1 to find prefix matches up to y
        cntSigs = len(sigOrder)
        for idxA in range(cntSigs):
            for idxB in range(idxA + 1, cntSigs):
                grpA = byFullSig[sigOrder[idxA]]
                grpB = byFullSig[sigOrder[idxB]]
                repA = grpA[0]
                repB = grpB[0]

                # counting consecutive identical complete pairs starting at turn 1
                prefixY = 0
                tIdx    = 1
                while True:
                    tplA = repA["turns"].get(tIdx)
                    tplB = repB["turns"].get(tIdx)
                    if tplA is None or tplB is None:
                        break
                    if not tplA[0] or not tplA[1] or not tplB[0] or not tplB[1]:
                        break
                    if tplA != tplB:
                        break
                    prefixY = tIdx
                    tIdx   += 1

                if prefixY < 1:
                    continue

                allRestTurns = sorted(set(repA["turnNums"]) | set(repB["turnNums"]))
                diffParts    = []
                onlyAParts   = []
                onlyBParts   = []
                sameAfterGap = []

                for idx3, tNum in enumerate(allRestTurns):
                    if tNum <= prefixY:
                        continue
                    inA = tNum in repA["turns"]
                    inB = tNum in repB["turns"]

                    if inA and inB:
                        tplA = repA["turns"][tNum]
                        tplB = repB["turns"][tNum]
                        if tplA == tplB:
                            sameAfterGap.append(f"{tNum:02d}")
                        else:
                            diffParts.append(describeDiffTurn(tNum, tplA, tplB))
                    elif inA:
                        onlyAParts.append(describeSoloTurn(tNum, repA["turns"][tNum]))
                    else:
                        onlyBParts.append(describeSoloTurn(tNum, repB["turns"][tNum]))

                partialMatches.append({
                    "grpA":         grpA,
                    "grpB":         grpB,
                    "prefixY":      prefixY,
                    "diffParts":    diffParts,
                    "onlyAParts":   onlyAParts,
                    "onlyBParts":   onlyBParts,
                    "sameAfterGap": sameAfterGap,
                })

    print("\n=== Identical chats (all req-0x/rsp-0x pairs identical) ===")
    if len(fullIdenticalGroups) == 0:
        print("  none")
    else:
        for idx1, grp in enumerate(fullIdenticalGroups):
            rep  = grp[0]
            note = f"{rep['cntComplete']} pair(s)"
            if rep["cntIncomplete"] > 0:
                note += f", {rep['cntIncomplete']} incomplete"
            print(f"  group {idx1 + 1} ({note}):")
            for idx2, rec in enumerate(grp):
                print(f"    - {rec['rel']}")

    print("\n=== Partially identical chats (pairs 01..y identical, rest differ or lack counterpart) ===")
    if len(partialMatches) == 0:
        print("  none")
    else:
        for idx1, item in enumerate(partialMatches):
            lblA = formatGroupLabel(item["grpA"])
            lblB = formatGroupLabel(item["grpB"])
            yVal = item["prefixY"]

            details = [f"identical: 01..{yVal:02d}"]
            if len(item["diffParts"]) > 0:
                details.append("differ: [" + ", ".join(item["diffParts"]) + "]")
            if len(item["onlyAParts"]) > 0:
                details.append("only in A: [" + ", ".join(item["onlyAParts"]) + "]")
            if len(item["onlyBParts"]) > 0:
                details.append("only in B: [" + ", ".join(item["onlyBParts"]) + "]")
            if len(item["sameAfterGap"]) > 0:
                details.append("also identical after gap: [" + ", ".join(item["sameAfterGap"]) + "]")

            print(f"  match {idx1 + 1}: " + " | ".join(details))
            print(f"    A: {lblA}")
            print(f"    B: {lblB}")

    print(
        f"\n[check] summary: {cntTotal} dirs | "
        f"{cntMovedOrphans} orphans moved | "
        f"{cntRenamedDir} padded dirs ({cntRenamedMd} summaries) | "
        f"{len(missingRecs)} missing required files | "
        f"{len(fullIdenticalGroups)} identical groups | "
        f"{len(partialMatches)} partial matches"
    )