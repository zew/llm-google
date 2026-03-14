import  os
from    pathlib import Path

from    google import genai
from    google.genai import types


def imageModel(fn: Path):

    baseDir = Path.cwd() / "nano-banana"
    imgPth  = baseDir / fn

    print("creating client...", end=" ")
    client = genai.Client(
        vertexai=True,
        api_key=os.environ.get("GOOGLE_CLOUD_API_KEY"),
    )
    print("done")


    bts = imgPth.read_bytes()

    model = "gemini-3-pro-image-preview"
    cnts = [
        types.Content(
            role="user",
            parts=[
                {"text": 
                 """
                    order the face portraits of the characters.
                    
                    place each different character in a new row.
                    
                    Put the Name of the character into the first cell of the row.

                    Dilbert    dilbert-view-1   dilbert-view-2   ...
                    Alice      alice-view-1     alice-view-2     ...

                    Make each cell in aspect one-to-one

                    Scale the character images to fit into their cell.
                 """
                },
                {
                    "inline_data": {
                        "mime_type": "image/png",
                        "data": bts
                    }
                }
            ]
        )
    ]

    cfg = types.GenerateContentConfig(
        temperature = 1,
        top_p = 0.95,
        max_output_tokens = 32768,
        response_modalities = ["TEXT", "IMAGE"],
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
        image_config=types.ImageConfig(
            aspect_ratio="1:1",
            image_size="1K",
            output_mime_type="image/png",
        ),
    )

    imgIdx = 0

    for chunk in client.models.generate_content_stream(
        model    = model,
        contents = cnts,
        config   = cfg,
    ):

        if chunk.text:
            print(chunk.text, end="")

        if not chunk.candidates:
            continue

        for idx1, part in enumerate(chunk.candidates[0].content.parts):

            if hasattr(part, "inline_data") and part.inline_data:

                outPth = baseDir /  Path(f"generated_{imgIdx}.png")
                outPth.write_bytes(part.inline_data.data)

                print(f"\nimage saved: {outPth}")

                imgIdx += 1        

