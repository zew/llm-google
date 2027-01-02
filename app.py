# print("clearing terminal")
# print("\033[2J\033[3J\033[H", end="", flush=True)

import time
tImports = time.perf_counter()


import sys
import argparse
import re

from   pathlib  import Path



from   lib.util                 import stackTrace
# constants
from   lib.filesystem           import dirCurrent, dirCloud, dirCloudUnpacked
from   lib.filesystem           import recentMdFiles, createNewReq, initWorkspace

from   lib.llm                  import genCC


print(f"imports1 {time.perf_counter() - tImports:.1f}s")


parser = argparse.ArgumentParser()
parser.add_argument("-c", "--config",   nargs="?", default=None, const="coding", )
parser.add_argument("--cc",             type=int,  default=None, help="number of chat completion, default is highest")
parser.add_argument("--summarize",      action="store_true")
parser.add_argument("--classify",       action="store_true")
parser.add_argument("--pin",            choices=["ignore", "include", "withdraw"], default="ignore", help="handling pinned directories during --classify")
parser.add_argument("--full-context",   action="store_true")
parser.add_argument("--grounding",      action="store_true", default=False)
parser.add_argument("--cloud_download", type=str, help="Google Cloud Bucket name - containing Vertex AI Studio")
parser.add_argument("--cloud_process",  type=str, help="Google Cloud Bucket name")
parser.add_argument("--unpack",         action="store_true", help="Unpack downloaded JSON chats into markdown files")
parser.add_argument("--check",          action="store_true", default=False, help="checking chat directories for dupes and duds")
args = parser.parse_args()

isNew         = args.config is not None
configSet     = args.config or "coding"   # fallback - genCC gets valid value
ccNum         = args.cc
isSummarize   = args.summarize
isClassify    = args.classify
pinMode       = args.pin
isCheck       = args.check
isFullCtx     = args.full_context
isGrounding   = args.grounding
googleBucket1 = args.cloud_download
googleBucket2 = args.cloud_process
googleBucketUnpack = args.unpack


# ensuring workspace and seeded configs exist before running commands
initWorkspace()


if googleBucket1:
    from lib.tool_download_cloud import downloadChatFromCloud, processDownloaded
    downloadChatFromCloud(googleBucket1)
    outDir = dirCloud / googleBucket1
    processDownloaded(outDir)
    sys.exit(0)


if googleBucket2:
    from lib.tool_download_cloud import processDownloaded
    outDir = dirCloud / googleBucket2
    processDownloaded(outDir)
    sys.exit(0)


if googleBucketUnpack:
    from lib.tool_download_cloud import unpackChats
    inDir  = dirCloud
    outDir = dirCloudUnpacked # cannot be a subdir
    unpackChats(inDir, outDir)
    sys.exit(0)


# preventing accidental llm call when passing --pin without --classify
if pinMode != "ignore" and not isClassify:
    print("parameter --pin requires --classify")
    sys.exit(-1)


if isClassify:
    from lib.tool_classify import classify
    classify(pinMode)
    sys.exit(0)


if isCheck:
    from lib.tool_check import checkChats
    checkChats()
    sys.exit(0)


if isSummarize:
    from lib.tool_summarize import createSummaries
    createSummaries()
    sys.exit(0)



inpDir = dirCurrent

inpPth, fSeq, nextReq, nextRsp = recentMdFiles(inpDir, ccNum)
if inpPth is None:
    if isNew:
        # seeding virtual 00 prefix so first --new creates 01
        inpPth = inpDir / "00"
    else:
        print("run with --new to initialize first chat directory")
        sys.exit(-1)



print(f"\tinp path {inpPth}")
cntTotal = len(fSeq)
for idx1, sq in enumerate(fSeq):
  if idx1 < 2 or idx1 >= cntTotal - 2:
    pass
    # print(f"\t {sq}")
  elif idx1 == 2:
    pass
    # print(f"\t ...")
print(f"\t  next req name {nextReq} - next resp name is {nextRsp}")






if isNew:
  try:
    # extracting the numeric prefix from the current directory name to increment it
    match = re.match(r"^(\d+)", Path(inpPth).name)
    if match:
        maxNum = int(match.group(1))
    else:
        maxNum = 0
    nextCC = f"{maxNum + 1:02d}"

    nextPth = Path(inpPth).parent / nextCC
    nextPth.mkdir(parents=True, exist_ok=True)

    # creating context subdirectory automatically
    ctxPth = nextPth / "context"
    ctxPth.mkdir(parents=True, exist_ok=True)

    # writing config file
    pthCfg = nextPth / "set.cfg"
    if not pthCfg.exists():
        pthCfg.write_text(configSet, encoding="utf-8")

    createNewReq(nextPth, "req-01.md")

  except Exception as exc:
    stackTrace(exc)
    print(f"failed to create new request directory and file")
    sys.exit(-1)

  # exiting immediately after initializing new chat folder
  sys.exit(0)


tGen = time.perf_counter()
rspLast = genCC(inpPth, fSeq, nextReq, nextRsp, configSet, isFullCtx, isGrounding)
print(f"genCC total: {time.perf_counter() - tGen:.2f}s")



