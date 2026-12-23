import hashlib
import re
from   pathlib import Path

from   lib.util       import stackTrace
from   lib.filesystem import dirData, dirCurrent, dirArchive, chaffDirName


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
    reqNames = ["set.cfg", "req-01.md", "rsp-01.md"]
    for idx1, fn in enumerate(reqNames):
        if not (pth / fn).is_file():
            missing.append(fn)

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
    allDirs  = collectChatDirs()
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
        f"{len(missingRecs)} missing required files | "
        f"{len(fullIdenticalGroups)} identical groups | "
        f"{len(partialMatches)} partial matches"
    )