import sys
import shutil
import re
from   pathlib import Path

from   lib.util import stackTrace
from   lib.filesystem import dirCurrent, dirArchive, pinSuffix, chaffDirName

chatsRetainInRoot = 2


def withdrawPinned(inpDir: Path, archiveDir: Path):
    if not archiveDir.exists():
        print(f"archive directory {archiveDir} does not exist")
        return

    inpDir.mkdir(parents=True, exist_ok=True)

    # tracking existing numeric prefixes in current to warn on collisions
    existingNums = {}
    for idx1, curChild in enumerate(inpDir.iterdir()):
        if not curChild.is_dir():
            continue
        match = re.match(r"^(\d+)", curChild.name)
        if match:
            existingNums[int(match.group(1))] = curChild.name

    cntMoved = 0

    for idx1, cfgDir in enumerate(sorted(archiveDir.iterdir())):
        # skipping non-config entries
        if not cfgDir.is_dir() or re.match(r"^\d+$", cfgDir.name):
            continue

        cfgChildren = sorted(cfgDir.iterdir())
        for idx2, childDir in enumerate(cfgChildren):
            if not childDir.is_dir():
                continue
            # skipping chaff subfolder holding non-pinned chats
            if childDir.name == chaffDirName:
                continue

            match = re.match(r"^(\d+)", childDir.name)
            if not match:
                continue

            chatNumStr = match.group(1)
            chatNum    = int(chatNumStr)

            # restoring pin suffix on withdrawn directory
            if childDir.name.endswith(pinSuffix):
                destName = childDir.name
            else:
                destName = f"{childDir.name}{pinSuffix}"

            destPath = inpDir / destName
            if destPath.exists():
                print(f"skipping withdraw of {childDir}: target {destPath} already exists")
                continue

            if chatNum in existingNums:
                print(f"[warn] numeric prefix {chatNumStr} already present in {inpDir} ({existingNums[chatNum]})")

            try:
                shutil.move(str(childDir), str(destPath))
                cntMoved += 1
                existingNums[chatNum] = destName
                print(f"withdrew {childDir} to {destPath}")

                # moving matching summary markdown files back alongside chat directory
                for idx3, mdFile in enumerate(cfgDir.glob(f"{chatNumStr}-*.md")):
                    try:
                        mdDestPath = inpDir / mdFile.name
                        if mdDestPath.exists():
                            print(f"skipping summary {mdFile.name}: target {mdDestPath} already exists")
                            continue
                        shutil.move(str(mdFile), str(mdDestPath))
                        print(f"withdrew summary {mdFile.name} to {inpDir}")
                    except Exception as exc:
                        stackTrace(exc)
                        print(f"failed to withdraw summary file {mdFile.name} to {inpDir}")

            except Exception as exc:
                stackTrace(exc)
                print(f"failed to withdraw directory {childDir} to {destPath}")

    print(f"withdrew {cntMoved} pinned directories to {inpDir}")


def classify(pinMode="ignore"):
    inpDir = dirCurrent
    archiveDir = dirArchive

    if pinMode == "withdraw":
        withdrawPinned(inpDir, archiveDir)
        return

    if inpDir.exists():
        chatDirs = []
        for idx1, child in enumerate(inpDir.iterdir()):
            if not child.is_dir():
                continue
                
            match = re.match(r"^(\d+)", child.name)
            if not match:
                continue

            try:
                chatNum = int(match.group(1))
                chatDirs.append(child)
            except Exception as exc:
                stackTrace(exc)
                print(f"skipping directory {child.name} during classification scan")

        def numericKey(pth):
            try:
                match = re.match(r"^(\d+)", pth.name)
                if match:
                    return int(match.group(1))
                return 0
            except Exception as exc:
                stackTrace(exc)
                print(f"failed to parse directory name to int for {pth.name}")
                return 0

        chatDirs.sort(key=numericKey)

        if len(chatDirs) > chatsRetainInRoot:
            dirsToMove = chatDirs[:-chatsRetainInRoot]

            for idx2, chatDir in enumerate(dirsToMove):
                try:
                    # keeping pinned directories in current unless explicitly included
                    if pinMode == "ignore" and chatDir.name.endswith(pinSuffix):
                        print(f"skipping pinned directory {chatDir.name}")
                        continue

                    cfgPath = chatDir / "set.cfg"
                    configVal = "coding"
                    
                    if cfgPath.exists():
                        readVal = cfgPath.read_text(encoding="utf-8").strip()
                        if readVal != "":
                            configVal = readVal

                    # routing pinned chats to config root and non-pinned chats to chaff subfolder
                    if chatDir.name.endswith(pinSuffix):
                        destName  = chatDir.name[:-len(pinSuffix)]
                        targetDir = archiveDir / configVal
                    else:
                        destName  = chatDir.name
                        targetDir = archiveDir / configVal / chaffDirName

                    targetDir.mkdir(parents=True, exist_ok=True)
                    
                    destPath = targetDir / destName
                    if destPath.exists():
                        print(f"skipping {chatDir.name}: target {destPath} already exists")
                        continue

                    shutil.move(str(chatDir), str(destPath))
                    print(f"moved {chatDir.name} to {destPath}")
                    
                    match = re.match(r"^(\d+)", destName)
                    if match:
                        chatNumStr = match.group(1)
                        for idx3, mdFile in enumerate(inpDir.glob(f"{chatNumStr}-*.md")):
                            try:
                                mdDestPath = targetDir / mdFile.name
                                shutil.move(str(mdFile), str(mdDestPath))
                                print(f"moved summary {mdFile.name} to {targetDir}")
                            except Exception as exc:
                                stackTrace(exc)
                                print(f"failed to move summary file {mdFile.name} to {targetDir}")
                    
                except Exception as exc:
                    stackTrace(exc)
                    print(f"failed to move directory {chatDir.name} to category {configVal}")

    if archiveDir.exists():
        dirsToCheck = [archiveDir]
        for idx4, child in enumerate(archiveDir.iterdir()):
            if child.is_dir() and not re.match(r"^\d+$", child.name):
                dirsToCheck.append(child)
                # scanning chaff subfolder for numeric-only archived directories
                chaffDir = child / chaffDirName
                if chaffDir.exists() and chaffDir.is_dir():
                    dirsToCheck.append(chaffDir)
                
        for idx5, currentDir in enumerate(dirsToCheck):
            for idx6, childDir in enumerate(currentDir.iterdir()):
                if not childDir.is_dir():
                    continue
                    
                if re.match(r"^\d+$", childDir.name):
                    matchingFiles = list(currentDir.glob(f"{childDir.name}-*.md"))
                    if len(matchingFiles) > 0:
                        summaryFile = matchingFiles[0]
                        slug = summaryFile.stem.split("-", 1)[1] if "-" in summaryFile.stem else "summary"
                        newDirName = f"{childDir.name}-{slug}"
                        newDirPath = currentDir / newDirName
                        try:
                            childDir.rename(newDirPath)
                            print(f"renamed archived directory {childDir.name} to {newDirName}")
                        except Exception as exc:
                            stackTrace(exc)
                            print(f"failed to rename archived directory {childDir.name}")