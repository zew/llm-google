"""

Nano Banana requires `client.models.generate_images` endpoint.
    It returns `GeneratedImage` objects containing raw image bytes.     
    `genImg` routes to Nano Banana 

"""
import os
import sys
import re
import subprocess

from   pathlib import Path
from   datetime import datetime

from   google import genai
from   google.genai import types


from   lib.filesystem import recentMdFiles
from   lib.util       import stackTrace


inpPth, fSeq, nextReq, nextRsp = recentMdFiles()


def genCC(fileSeq, context="coding.md", isImg=False, isGenImg=False):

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

      """
          Reference uploaded images in  reqXX.md prompt,
          by natural language  "In the first image...",
          or "In the image named 'comic.png' (if you provided the name in text)...".

          Response images:
          Gemini text-generation models (like gemini-2.5-pro) do not output images in the text stream.
          To generate images, use Nano Banana via a separate API call (client.models.generate_images).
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
      validReq = False
      newReq = inpPth / nextReq
      if newReq.exists():
        nt = newReq.read_text()
        if len(nt) < 8:
          pass
        else:
          validReq = True
      else:
          validReq = False
      if not validReq:
        print(f"\nlast response already given - creating empty new req {nextReq}")
        newReq.write_text("")
        vsCodeExe = Path(r"C:\Users\pbu\AppData\Local\Programs\Microsoft VS Code\Code.exe")
        try:
          subprocess.run(
              [
                  str(vsCodeExe),
                  str(newReq)
              ]
          )
        except Exception as exc:
          stackTrace(exc)
          print(f"wanted to open vs code with file {newReq}")
          print(exc)
        os._exit(-1)





  print("creating client...", end=" ")
  client = genai.Client(
      vertexai=True,
      api_key=os.environ.get("GOOGLE_CLOUD_API_KEY"),
  )
  print("done")

  if isGenImg:
    print("Generating image with Nano Banana...")
    try:
      imgPrompt = fileSeq[-1].read_text().strip()
      
      # gemini-3.1-flash-image-preview returned 404. 
      # Using the Generally Available (GA) Nano Banana model.
      # Fallback for Vertex AI if this fails: "imagen-3.0-generate-002"
      imgMdl = "gemini-2.5-flash-image"      
      imgCfg = types.GenerateImagesConfig(
          number_of_images=1,
          output_mime_type="image/png",
          aspect_ratio="1:1"
      )
      
      imgRsp = client.models.generate_images(
          model=imgMdl,
          prompt=imgPrompt,
          config=imgCfg
      )
      
      for idx2, genImg in enumerate(imgRsp.generated_images):
          outImgPth = inpPth / f"generated_{idx2}.png"
          outImgPth.write_bytes(genImg.image.image_bytes)
          print(f"Saved generated image to {outImgPth}")
          
      rspText = f"Generated {len(imgRsp.generated_images)} images using {imgMdl}."
      with (inpPth / nextRsp).open("w", encoding="utf-8") as f:
          f.write(rspText)
      return rspText
      
    except Exception as exc:
      stackTrace(exc)
      return str(exc)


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


isNew    = False
isImg    = False
isGenImg = False
context  = "coding.md"
argList  = sys.argv
for idx1, myArg in enumerate(argList):
    print(f" arg {idx1} {myArg}")
    if myArg == "new":
      isNew = True
    if myArg == "img":
      isImg = True
    if myArg == "genImg":
      isGenImg = True
    if myArg == "bio":
      context = "bio.md"
    if myArg == "bio.md":
      context = "bio.md"

if isNew:
  try:
    maxNum = int(Path(inpPth).name)
    nextCC = f"{maxNum + 1:02d}"

    nextPth = Path(inpPth).parent / nextCC
    nextPth.mkdir(parents=True, exist_ok=True)
    nextReq = nextPth / "req1.md"
    nextReq.write_text("")
    print(f"Created new directory and file: {nextReq}")
    os._exit(0)
  except Exception as exc:
    stackTrace(exc)


rspLast = genCC(fSeq, context, isImg, isGenImg)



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
  print(exc)
