import os
import sys
import argparse

from   pathlib  import Path

from   google import genai
from   google.genai import types


from   lib.util       import stackTrace
from   lib.filesystem import recentMdFiles, createNewReq, buildSlugExt
from   lib.nanobanana import imageModel



inpPth, fSeq, nextReq, nextRsp = recentMdFiles()


def genCC(fileSeq, context="coding.md"):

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
          print(f"\tpython file: {relPath}")
      except Exception as exc:
        stackTrace(exc)

      """
          Reference uploaded images in  reqXX.md prompt,
          by natural language  "In the first image...",
          or "In the image named 'comic.png' (if you provided the name in text)...".

          Response images:
          Gemini text-generation models (like gemini-2.5-pro) do not output images in the text stream.
      """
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
            print(f"\timage: {imgFile.name}")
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



  """
  As of March 2026, the following Gemini models are available for chat completion:

  Flash - cost-effective lightweight model

       gemini-3.1-pro-preview               1M context window, advanced reasoning, coding. 64k output tokens 
       gemini-3-flash-preview               strong in coding, less reasoning depth, close to pro
       gemini-3.1-flash-lite-preview        Cost-efficient, fast, high-volume.
       gemini-3.1-pro-preview-customtools   specifically for bash and custom tools.

       gemini-2.5-pro, gemini-2.5-flash, gemini-2.5-flash-lite
  """

  mdl = "gemini-3.1-pro-preview"

  tools = [
    types.Tool(google_search=types.GoogleSearch()),
  ]


  #  gemini-3.1-pro-preview   0.0  -  2.0
  #  coding:           0.0 - 0.1
  #  creative work -   >0.7+
  if context == "coding.md":
    modelTemp = 0.05
  else:
    modelTemp = 0.5
  print(f"model temperature is {modelTemp}")

  cfg = types.GenerateContentConfig(

    tools = tools,
    thinking_config=types.ThinkingConfig(
      thinking_level="HIGH",
    ),

    temperature = modelTemp,
    top_p = 0.95,
    # strictest output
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
parser.add_argument("--new",        action="store_true")
parser.add_argument("--context",    type=str, default="coding.md")
parser.add_argument("--nanobanana", action="store_true")
args = parser.parse_args()

isNew   = args.new
context = args.context
isNanoBanana = args.nanobanana


if isNanoBanana:
  imageModel( ["template.png", "character-map.jpg"])
  sys.exit(-1)




if not context.endswith(".md"):
    context += ".md"
contextPath = Path("contexts") / context
if not contextPath.exists():
    print(f"Context file {contextPath} does not exist.")
    sys.exit(-1)



if isNew:
  try:
    maxNum = int(Path(inpPth).name)
    nextCC = f"{maxNum + 1:02d}"

    nextPth = Path(inpPth).parent / nextCC
    nextPth.mkdir(parents=True, exist_ok=True)
    createNewReq(nextPth, "req1.md")
  except Exception as exc:
    stackTrace(exc)


rspLast = genCC(fSeq, context)



# create slug
buildSlugExt(fSeq[0])
