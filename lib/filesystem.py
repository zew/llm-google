import sys
import subprocess
import shutil
import re

from   math    import floor
from   pathlib import Path
from   math    import floor


from   lib.util       import stackTrace

# relative data paths for workspace separation
dirSeed          = Path("configs-seed")
dirData          = Path("../llm-chats")
dirCurrent       = dirData / "current"
dirArchive       = dirData / "archive"
dirConfigs       = dirData / "configs"
dirCloud         = dirData / "cloud"
dirCloudUnpacked = dirData / "cloud-unpacked"
dirOrphans       = dirData / "tmp-orphans"
pinSuffix        = "--pin"
chaffDirName     = "chaff"


def initWorkspace():
    # creating current chat directory if missing
    if not dirCurrent.exists():
        try:
            dirCurrent.mkdir(parents=True, exist_ok=True)
            print(f"[filesystem] created {dirCurrent}")
        except Exception as exc:
            stackTrace(exc)
            print(f"[filesystem] failed to create {dirCurrent}")
            sys.exit(-1)

    # creating and seeding configs directory if missing
    if not dirConfigs.exists():
        try:
            if dirSeed.exists():
                shutil.copytree(dirSeed, dirConfigs)
                print(f"[filesystem] created and seeded {dirConfigs} from {dirSeed}")
            else:
                dirConfigs.mkdir(parents=True, exist_ok=True)
                print(f"[filesystem] seed dir {dirSeed} missing, created empty {dirConfigs}")
        except Exception as exc:
            stackTrace(exc)
            print(f"[filesystem] failed to seed {dirConfigs}")
            sys.exit(-1)



def openInVsCode(pth):
    try:
        vsCodeExe = shutil.which("code")
        if vsCodeExe is None:
            try:
                vsCodeExe = subprocess.check_output(["which", "code"], text=True).strip()
            except Exception as exc:
                stackTrace(exc)
                vsCodeExe = "code"
        
        pth = Path(pth)

        projectPath = Path(__file__).resolve().parent.parent

        # --- call VS Code ---
        subprocess.run([
            vsCodeExe,
            "--reuse-window",
            str(projectPath),
            "--goto",
            str(pth)
        ])

    except Exception as exc:
        stackTrace(exc)
        print(f"wanted to open vs code with file {pth} and project path  {projectPath}")


def createNewReq(inpPth, nextReqName):
    newReq = inpPth / nextReqName
    validReq = False
    if newReq.exists():
        nt = newReq.read_text(encoding="utf-8")
        if len(nt) >= 8:
            validReq = True
    
    if not validReq:
        print(f"\ncreating empty new req {nextReqName}")
        newReq.write_text("")
        openInVsCode(newReq)
        sys.exit(-1)


def recentMdFiles(inpDir, ccNum=None):
    
    maxNum = -1
    pthHighestDir = None

    if ccNum is not None:
        # matching leading digits numerically to handle 2-digit and 3-digit padded directories
        for idx1, child in enumerate(inpDir.iterdir()):
            if not child.is_dir():
                continue
            match = re.match(r"^(\d+)", child.name)
            if match and int(match.group(1)) == ccNum:
                pthHighestDir = child
                break
                
        if pthHighestDir is None:
            print(f"Directory for chat number {ccNum} does not exist.")
            return None, [], None, None

    else:
        for idx1, child in enumerate(inpDir.iterdir()):
            if not child.is_dir():
                continue
                
            match = re.match(r"^(\d+)", child.name)
            if not match:
                continue

            try:
                currentNum = int(match.group(1))
                if currentNum > maxNum:
                    maxNum = currentNum
                    pthHighestDir = child
            except Exception as exc:
                stackTrace(exc)
                print(f"failed to parse directory name {child.name} to int")
                sys.exit(-1)


    if pthHighestDir is not None:
        mdFiles = []
        for idx1, child in enumerate(pthHighestDir.iterdir()):
            if child.is_file() and child.suffix == ".md":
                # skipping separate thought sidecar files
                if child.name.endswith(".thoughts.md"):
                    continue
                # only request and response files
                if child.name.startswith("req") or child.name.startswith("rsp"):
                    mdFiles.append(child)

        # sort by the NUMBER in the filename
        def numericKey(pth):
            # matching optional hyphen and leading zeros (e.g., req1, req-01, rsp02)
            match = re.search(r"(?:req|rsp)-?(\d+)", pth.stem, re.IGNORECASE)
            if match:
                return int(match.group(1))
            else:
                return 0

        mdFiles.sort(key=numericKey)

        nextIdx = floor(len(mdFiles) / 2)

        nextReq = f"req-{nextIdx + 1:02d}.md"
        nextRsp = f"rsp-{nextIdx + 1:02d}.md"

        return pthHighestDir, mdFiles, nextReq, nextRsp

    else:
        print("No directories found in", inpDir)
        return None, [], None, None