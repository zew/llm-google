import  os
from    pathlib import Path
from    typing  import List

from    google import genai
from    google.genai import types


def imageModel(fns: List[str]):

    baseDir = Path.cwd() / "nano-banana"

    print("creating client...", end=" ")
    client = genai.Client(
        vertexai=True,
        api_key=os.environ.get("GOOGLE_CLOUD_API_KEY"),
    )
    print("done")

    myParts=[
        {"text": 
            """
            take the template and insert the ACTUAL images from the character from character map into the slots.

            Throw out all existing images.

            Crop the character images to their head and shoulders

            Scale the character images to fit into the respective template cell.

            Magnify and crop - but dont change otherwise.

            Dont create the characters yourself - only pick them from the second image.
            
            """
        },
    ]
    
    for fn in fns:
        imgPth  = baseDir / fn
        bts = imgPth.read_bytes()
        myParts.append(
            {
                "inline_data": {
                    "mime_type": "image/png",
                    "data": bts
                }
            }
        )



    # model = "gemini-3.1-flash-image-preview"
    model = "gemini-3-pro-image-preview"
    cnts = [
        types.Content(
            role="user",
            parts=myParts
        )
    ]

    myTemp = 1
    myTemp = 0.01

    cfg = types.GenerateContentConfig(
        temperature = myTemp,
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

                outPth = baseDir /  Path(f"out{imgIdx:02}_temp{int(myTemp*100):03}.png")
                
                cntr = 0
                while outPth.exists():
                    cntr += 1
                    outPth = outPth.with_name( f"{outPth.stem}_{cntr:02}{outPth.suffix}"  )

                outPth.write_bytes(part.inline_data.data)

                print(f"\nimage saved: {outPth}")

                imgIdx += 1        

