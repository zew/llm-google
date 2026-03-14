import os
import re
import argparse

from   pathlib import Path
from   datetime import datetime

from   google import genai
from   google.genai import types


from   lib.util       import stackTrace
from   lib.filesystem import recentMdFiles, createNewReq



   

inpPth, fSeq, nextReq, nextRsp = recentMdFiles()


def genCC(fileSeq, context="coding.md", isImg=False):

  contextCnt = Path(f"contexts/{context}").read_text()
  dbg = contextCnt.replace('\n', ' ',-1)[:144]
  print(f"context is: {dbg}")

  # build chat completion
  #    cnts = [
  #      Path("req1.md").read_text(),
  #      Path("rsp1.md").read_text(),
  #      Path("req2.md").read_text(),
  #    ]
  cnts = []
  for idx, pth in enumerate(fileSeq):

    txt = pth.read_text().strip()

    if txt == "":
      print(f"skipping empty file {pth}")
      continue

    if idx == 0:
      myFile = ""
      pyPth = inpPth / "input.py"
      if pyPth.exists():
        pass
        # ValueError: This method is only supported in the Gemini Developer client.
        # myFile = client.files.upload(file=str(pyPth))

      partsList = [
        types.Part.from_text(
            text= contextCnt
        ),
        types.Part.from_text(
            text= txt
        ),
      ]

      try:
        for idx1, pyFile in enumerate(inpPth.rglob("*.py")):
          pyText = pyFile.read_text()
          relPath = pyFile.relative_to(inpPth)
          partsList.append(
            types.Part.from_text(
                text=f"File {relPath}:\n```python\n{pyText}\n```\n"
            )
          )
          print(f"Attached python file: {relPath}")
      except Exception as exc:
        stackTrace(exc)

      """
          Reference uploaded images in  reqXX.md prompt,
          by natural language  "In the first image...",
          or "In the image named 'comic.png' (if you provided the name in text)...".

          Response images:
          Gemini text-generation models (like gemini-2.5-pro) do not output images in the text stream.
      """
      if isImg:
        try:
          for idx1, imgFile in enumerate(inpPth.iterdir()):
            if imgFile.suffix.lower() in [".png", ".jpg", ".jpeg"]:
              imgBytes = imgFile.read_bytes()
              mimeType = "image/png" if imgFile.suffix.lower() == ".png" else "image/jpeg"
              partsList.append(
                types.Part.from_bytes(
                    data=imgBytes,
                    mime_type=mimeType
                )
              )
              print(f"Attached image: {imgFile.name}")
        except Exception as exc:
          stackTrace(exc)



      # first element - prepend context
      el =  types.Content(
        role="user",
        parts=partsList
      )



    else:
      rl = "user"
      if idx%2 == 1:
         rl = "assistant"
      el =  types.Content(
        role=rl,
        parts=[
          types.Part.from_text(
              text= txt
          ),
        ]
      )

    cnts.append(el)



    # create next resquest markdown and open in editor
    if (len(cnts)%2) == 0:
      createNewReq(inpPth, nextReq)





  print("creating client...", end=" ")
  client = genai.Client(
      vertexai=True,
      api_key=os.environ.get("GOOGLE_CLOUD_API_KEY"),
  )
  print("done")


  mdl = "gemini-3.1-pro-preview"
  if isImg:
    mdl = "gemini-2.5-pro"

  tools = [
    types.Tool(google_search=types.GoogleSearch()),
  ]

  cfg = types.GenerateContentConfig(

    tools = tools,
    thinking_config=types.ThinkingConfig(
      thinking_level="HIGH",
    ),

    #  gemini-3.1-pro-preview   0.0  -  2.0
    #  coding:           0.0 - 0.1
    #  creative work -   >0.7+
    temperature = 0.1,
    top_p = 0.95,
    # stricest output
    # top_p = 1.0,

    max_output_tokens = 65535,
    safety_settings = [types.SafetySetting(
      category="HARM_CATEGORY_HATE_SPEECH",
      threshold="OFF"
    ),types.SafetySetting(
      category="HARM_CATEGORY_DANGEROUS_CONTENT",
      threshold="OFF"
    ),types.SafetySetting(
      category="HARM_CATEGORY_SEXUALLY_EXPLICIT",
      threshold="OFF"
    ),types.SafetySetting(
      category="HARM_CATEGORY_HARASSMENT",
      threshold="OFF"
    )],

  )

  rsp = ""
  try:
    for chunk in client.models.generate_content_stream(
          model    = mdl,
          contents = cnts,
          config   = cfg,
      ):
      if not chunk.candidates or not chunk.candidates[0].content or not chunk.candidates[0].content.parts:
          continue
      print(chunk.text, end="")
      rsp += chunk.text
  except Exception as exc:
    stackTrace(exc)


  with (inpPth / nextRsp ).open("w", encoding="utf-8") as f:
    f.write(rsp)

  return rsp



print(f"inp path {inpPth}")
for idx, sq in enumerate(fSeq):
  print(f"\t {sq}")
print(f" next req name {nextReq} - next resp name is {nextRsp}")


parser = argparse.ArgumentParser()
parser.add_argument("--new", action="store_true")
parser.add_argument("--context", type=str, default="coding.md")
args = parser.parse_args()

isNew = args.new
context = args.context

if not context.endswith(".md"):
    context += ".md"

isImg = False
for idx1, child in enumerate(inpPth.iterdir()):
    if child.is_file() and child.suffix.lower() in [".png", ".jpg", ".jpeg"]:
        isImg = True
        break


if isNew:
  try:
    maxNum = int(Path(inpPth).name)
    nextCC = f"{maxNum + 1:02d}"

    nextPth = Path(inpPth).parent / nextCC
    nextPth.mkdir(parents=True, exist_ok=True)
    createNewReq(nextPth, "req1.md")
  except Exception as exc:
    stackTrace(exc)


rspLast = genCC(fSeq, context, isImg)



# create slug
try:
  req1 = fSeq[0].read_text()
  words = re.findall(r'\w+', req1.lower())
  slug = "-".join(words)[:60]  # limit chars
  slug = re.sub(r'[^a-z0-9\-]', '', slug)  # safe for filenames

  fileStat = fSeq[0].stat()  # file's modification date time
  dateHour = datetime.fromtimestamp(fileStat.st_mtime).strftime("%Y-%m-%d-%H")

  firstSubdir = fSeq[0].parents[len(fSeq[0].parents)-2]
  secndSubdir = fSeq[0].parents[len(fSeq[0].parents)-3]
  memoFile    = firstSubdir / f"{secndSubdir.name}-{dateHour}-{slug}.md"
  memoFile.write_text("")
except Exception as exc:
  stackTrace(exc)
