import sys
import argparse

from   pathlib  import Path



from   lib.util             import stackTrace
from   lib.filesystem       import recentMdFiles, createNewReq, buildSlugExt
from   lib.model_nanobanana import genImg
from   lib.model_normal     import genCC


parser = argparse.ArgumentParser()
parser.add_argument("--new",        action="store_true")
parser.add_argument("--context",    type=str, default="coding.md")
parser.add_argument("--nanobanana", action="store_true")
parser.add_argument("--cc",         type=int, default=None, help="number of chat completion, default is highest")
args = parser.parse_args()

isNew        = args.new
context      = args.context
isNanoBanana = args.nanobanana
ccNum        = args.cc


# if isNanoBanana:
#   genImg( ["template.png", "character-map.jpg"])
#   sys.exit(-1)


if not context.endswith(".md"):
    context += ".md"
contextPath = Path("contexts") / context
if not contextPath.exists():
    print(f"Context file {contextPath} does not exist.")
    sys.exit(-1)


inpPth, fSeq, nextReq, nextRsp = recentMdFiles(ccNum)

if inpPth is None:
    sys.exit(-1)




print(f"inp path {inpPth}")
for idx, sq in enumerate(fSeq):
  print(f"\t {sq}")
print(f"\t  next req name {nextReq} - next resp name is {nextRsp}")


if isNew:
  try:
    maxNum = int(Path(inpPth).name)
    nextCC = f"{maxNum + 1:02d}"

    nextPth = Path(inpPth).parent / nextCC
    nextPth.mkdir(parents=True, exist_ok=True)
    createNewReq(nextPth, "req1.md")
  except Exception as exc:
    stackTrace(exc)


rspLast = genCC(inpPth, fSeq, isNanoBanana, nextReq, nextRsp, context)



# create slug
if len(fSeq) > 0:
    buildSlugExt(fSeq[0])
