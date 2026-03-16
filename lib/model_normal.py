import os
from   pathlib  import Path

from   google import genai
from   google.genai import types


from   lib.util             import stackTrace
from   lib.filesystem       import createNewReq


def genCC(inpPth: Path, fileSeq: list, isNanoBanana: bool, nextReq, nextRsp, context="coding.md"):

  contextCnt = Path(f"contexts/{context}").read_text()
  if isNanoBanana:
    contextCnt = Path(f"contexts/nano-banana.md").read_text()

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

      prts = [
        # first element - prepend context
        types.Part.from_text(
            text= contextCnt
        ),
        types.Part.from_text(
            text= txt
        ),
      ]


      # Reference uploaded python or images by natural language  "In the first image...",


      # add python files
      try:
        for idx1, pyFile in enumerate(inpPth.rglob("*.py")):
          pyText = pyFile.read_text()
          relPath = pyFile.relative_to(inpPth)
          prts.append(
            types.Part.from_text(
                text=f"File {relPath}:\n```python\n{pyText}\n```\n"
            )
          )
          print(f"\tpython file: {relPath}")
      except Exception as exc:
        stackTrace(exc)


      # add image files
      totalSize = 0
      try:
        for idx1, pth in enumerate(inpPth.iterdir()):
          if pth.suffix.lower() in [".png", ".jpg", ".jpeg"]:
            sz = pth.stat().st_size
            totalSize += sz
            bts = pth.read_bytes()
            mimeType = "image/png" if pth.suffix.lower() == ".png" else "image/jpeg"
            if isNanoBanana:
              prts.append(
                  {
                      "inline_data": {
                          "data": bts,
                          "mime_type": mimeType,
                      }
                  }
              )
              print(f"\timage for nano banana: {pth.name}")
            else:
              prts.append(
                types.Part.from_bytes(
                    data=bts,
                    mime_type=mimeType,
                )
              )
              print(f"\timage: {pth.name}")
      except Exception as exc:
        stackTrace(exc)

      print(f"\ttotal img size { int(100*totalSize/1024/1024)/100 } MB" )


      el =  types.Content(
        role="user",
        parts=prts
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


  if isNanoBanana:
    # model = "gemini-3.1-flash-image-preview"
    mdl = "gemini-3-pro-image-preview"

    if False:
      # if resource exhausted
      mdl = "gemini-2.5-flash-image-preview"
    
    modelTemp = 0.02

    cfg = types.GenerateContentConfig(
      # tools
      # thinking_config
      temperature = modelTemp,
      top_p = 0.95,
      max_output_tokens = 32769,                      # 32769 is the MAX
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
      response_modalities = ["TEXT", "IMAGE"],
      image_config=types.ImageConfig(
          aspect_ratio="1:1",
          image_size="1K",
          output_mime_type="image/png",
      ),
    )


  print(f"model temperature is {modelTemp}")


  rsp = ""
  imgIdx = 0
  try:
    for chunk in client.models.generate_content_stream(
          model    = mdl,
          config   = cfg,
          contents = cnts,
      ):

      print(chunk.text, end="")
      rsp += str(chunk.text)

      if not chunk.candidates or not chunk.candidates[0].content or not chunk.candidates[0].content.parts:
          print("not chunk.candidates, chunk.candidates[0].content, chunk.candidates[0].content.parts")
          continue
      for idx1, part in enumerate(chunk.candidates[0].content.parts):
          if hasattr(part, "inline_data") and part.inline_data:
              outPth = inpPth /  Path(f"out{imgIdx:02}_temp{int(modelTemp*100):03}.png")
              cntr = 0
              while outPth.exists():
                  cntr += 1
                  outPth = outPth.with_name( f"{outPth.stem}_{cntr:02}{outPth.suffix}"  )
              outPth.write_bytes(part.inline_data.data)
              print(f"\nimage saved: {outPth}")
              imgIdx += 1        


  except Exception as exc:
    stackTrace(exc)


  with (inpPth / nextRsp ).open("w", encoding="utf-8") as f:
    f.write(rsp)

  return rsp

