from   google.genai import types
from   pathlib import Path


codingText = Path("configs/coding.md").read_text()
req1       = Path("req1.md").read_text()
rsp1       = Path("rsp1.md").read_text()
req2       = Path("req2.md").read_text()


def contentsExample():
  cnts = [
    types.Content(
      role="user",
      parts=[
        types.Part.from_text(
            # text= biograText  + "\n" + req1
            text= codingText  + "\n" + req1
        ),
      ]
    ),
    types.Content(
      role="assistant",
      parts=[
        types.Part.from_text(
            text=rsp1
        ),
      ]
    ),
    types.Content(
      role="user",
      parts=[
        types.Part.from_text(
            text=req2
        ),
      ]
    ),
  ]
   

