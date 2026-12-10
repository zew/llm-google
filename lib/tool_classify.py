import sys
import shutil
import re
from   pathlib import Path

from   lib.util import stackTrace
from   lib.filesystem import dirCurrent, dirArchive

chatsRetainInRoot = 2

def classify():
    inpDir = dirCurrent
    archiveDir = dirArchive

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
                    cfgPath = chatDir / "set.cfg"
                    configVal = "coding"
                    
                    if cfgPath.exists():
                        readVal = cfgPath.read_text(encoding="utf-8").strip()
                        if readVal != "":
                            configVal = readVal
                    
                    targetDir = archiveDir / configVal
                    targetDir.mkdir(parents=True, exist_ok=True)
                    
                    destPath = targetDir / chatDir.name
                    shutil.move(str(chatDir), str(destPath))
                    print(f"moved {chatDir.name} to {targetDir}")
                    
                    match = re.match(r"^(\d+)", chatDir.name)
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

