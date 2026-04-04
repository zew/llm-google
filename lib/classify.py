import sys
import shutil
from   pathlib import Path

from   lib.util import stackTrace


def classify():
    inpDir = Path("chat-completions")
    if not inpDir.exists():
        return

    chatDirs = []
    for idx1, child in enumerate(inpDir.iterdir()):
        if not child.is_dir():
            continue
            
        if not child.name.isdigit():
            continue

        try:
            chatNum = int(child.name)
            chatDirs.append(child)
        except Exception as exc:
            stackTrace(exc)
            print(f"skipping directory {child.name} during classification scan")

    def numericKey(pth):
        try:
            return int(pth.name)
        except Exception as exc:
            stackTrace(exc)
            print(f"failed to parse directory name to int for {pth.name}")
            return 0

    chatDirs.sort(key=numericKey)

    if len(chatDirs) <= 3:
        return

    dirsToMove = chatDirs[:-3]

    for idx2, chatDir in enumerate(dirsToMove):
        try:
            cfgPath = chatDir / "set.cfg"
            configVal = "coding"
            
            if cfgPath.exists():
                readVal = cfgPath.read_text(encoding="utf-8").strip()
                if readVal != "":
                    configVal = readVal
            
            targetDir = inpDir / configVal
            targetDir.mkdir(parents=True, exist_ok=True)
            
            destPath = targetDir / chatDir.name
            shutil.move(str(chatDir), str(destPath))
            print(f"moved {chatDir.name} to {targetDir}")
            
            for idx3, mdFile in enumerate(inpDir.glob(f"{chatDir.name}-*.md")):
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

