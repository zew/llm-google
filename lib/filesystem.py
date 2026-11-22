import sys
import subprocess
import shutil
import re

from   math    import floor
from   pathlib import Path
from   math    import floor
from   collections import Counter


from   lib.util       import stackTrace

# relative data paths for workspace separation
dirSeed          = Path("configs-seed")
dirData          = Path("../llm-chats")
dirCurrent       = dirData / "current"
dirArchive       = dirData / "archive"
dirConfigs       = dirData / "configs"
dirCloud         = dirData / "cloud"
dirCloudUnpacked = dirData / "cloud-unpacked"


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
        prefix = f"{ccNum:02d}"
        for idx1, child in enumerate(inpDir.iterdir()):
            if child.is_dir() and child.name.startswith(prefix):
                pthHighestDir = child
                break
                
        if pthHighestDir is None:
            print(f"Directory starting with {prefix} does not exist.")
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


def buildSlugExt(reqFile):

  try:
    inpPth = reqFile.parent
    
    firstText = reqFile.read_text()
    words = re.findall(r'[a-z0-9]+', firstText.lower())
    
    stopWords = {
      "der", "die", "das", "und", "in", "den", "von", "zu", "mit", "ein", "eine", 
      "ist", "es", "nicht", "auch", "auf", "fuer", "dass", "sie", "sich", "wie", 
      "im", "des", "dem", "wir", "ich", "als", "an", "nach", "nur", "oder", "um", 
      "man", "aus", "aber", "wenn", "was", "kann", "mir", "mich", "dir", "dich", 
      "the", "to", "and", "a", "of", "in", "is", "it", "you", "that", "he", "was", 
      "for", "on", "are", "with", "as", "i", "his", "they", "be", "at", "one", 
      "have", "this", "from", "or", "had", "by", "not", "word", "but", "what", 
      "some", "we", "can", "out", "other", "were", "all", "there", "when", "up", 
      "use", "your", "how", "said", "an", "each", "she", "will", "then", "them",
      "these", "so", "some", "her", "would", "make", "like", "him", "into", "time",
      "has", "look", "two", "more", "write", "go", "see", "number", "no", "way",
      "could", "people", "my", "than", "first", "water", "been", "call", "who",
      "oil", "its", "now", "find", "long", "down", "day", "did", "get", "come",
      "made", "may", "part", "req", "rsp", "md", "python", "code"
    }

    filteredWords = []
    for idx1, word in enumerate(words):
      if word not in stopWords:
        if len(word) > 2:
          filteredWords.append(word)

    wordCounts = Counter(filteredWords)
    
    topWords = []
    for idx1, item in enumerate(wordCounts.most_common(5)):
      topWords.append(item[0])

    slug = "-".join(topWords)[:54]  # limit chars
    slug = re.sub(r'[^a-z0-9\-]', '', slug)  # safe for filenames

    firstSubdir = reqFile.parents[len(reqFile.parents)-2]
    secndSubdir = reqFile.parents[len(reqFile.parents)-3]
    memoFile    = firstSubdir / f"{secndSubdir.name}-{slug}.md"
    
    reqFiles = list(inpPth.glob("req*.md"))
    
    def numericKey(pth):
        # matching optional hyphen and leading zeros for request files
        match = re.search(r"req-?(\d+)", pth.stem, re.IGNORECASE)
        if match:
            return int(match.group(1))
        else:
            return 0

    reqFiles.sort(key=numericKey)

    allReqTexts = []
    for idx1, pth in enumerate(reqFiles):
      allReqTexts.append(pth.read_text())

    memoFile.write_text("\n-----\n".join(allReqTexts))

  except Exception as exc:
    stackTrace(exc)