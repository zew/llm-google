import  os
from    pathlib import Path
from    typing  import List

from    google import genai
from    google.genai import types


from   lib.util             import stackTrace


def genChatCompletionNanoBanana(inpPth: Path):

    """
        distinct file upload preparation

        distinct config

        distinct way of saving resulting image file

        integrated into genCC
    """


    print("\tcreating client...", end=" ")
    client = genai.Client(
        vertexai=True,
        api_key=os.environ.get("GOOGLE_CLOUD_API_KEY"),
    )
    print("done")

    txt = (inpPth / "req1.md").read_text()
    prts=[
        {"text": txt },
    ]

    fns = []
    for idx1, imgFile in enumerate(inpPth.iterdir()):
        if imgFile.suffix.lower() in [".png", ".jpg", ".jpeg"]:
            fns.append(imgFile)


    totalSize = 0
    for idx1, pth in enumerate(fns):
        sz = pth.stat().st_size
        totalSize += sz
        # print(idx1, pth.name, sz)
    print(f"\ttotal img size { int(100*totalSize/1024/1024)/100 } MB" )


    for pth in fns:
        bts = pth.read_bytes()
        print(f"\tappending {Path(pth).name} " )
        prts.append(
            {
                "inline_data": {
                    "mime_type": "image/png",
                    "data": bts
                }
            }
        )



    # model = "gemini-3.1-flash-image-preview"
    mdl = "gemini-3-pro-image-preview"
    cnts = [
        types.Content(
            role="user",
            parts=prts
        )
    ]

    modelTemp = 1
    modelTemp = 0.01

    cfg = types.GenerateContentConfig(
        temperature = modelTemp,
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

    chunkCntr = 0
    for chunk in client.models.generate_content_stream(
        model    = mdl,
        contents = cnts,
        config   = cfg,
    ):

        chunkCntr += 1
        print(f"\t chunk #{chunkCntr}")

        if chunk.text:
            print(chunk.text, end="")

        if not chunk.candidates:
            continue

        for idx1, part in enumerate(chunk.candidates[0].content.parts):
            try:

                print(f"\t    part #{idx1}")
                
                # handle legacy inline_data where bytes are embedded directly
                if hasattr(part, "inline_data") and part.inline_data and part.inline_data.data:
                    outPth = inpPth /  Path(f"out{imgIdx:02}_temp{int(modelTemp*100):03}.png")
                    cntr = 0
                    while outPth.exists():
                        cntr += 1
                        outPth = outPth.with_name( f"{outPth.stem}_{cntr:02}{outPth.suffix}"  )
                    outPth.write_bytes(part.inline_data.data)
                    print(f"\nimage saved: {outPth}")
                    imgIdx += 1        
                    
                # handle new file_data where images are exposed as files in the response
                elif hasattr(part, "file_data") and part.file_data and part.file_data.file_uri:
                    outPth = inpPth /  Path(f"out{imgIdx:02}_temp{int(modelTemp*100):03}.png")
                    cntr = 0
                    while outPth.exists():
                        cntr += 1
                        outPth = outPth.with_name( f"{outPth.stem}_{cntr:02}{outPth.suffix}"  )
                    try:
                        # download the actual bytes using the file_uri provided by the API
                        fileBytes = client.files.download(name=part.file_data.file_uri)
                        outPth.write_bytes(fileBytes)
                        print(f"\nimage saved from file_data: {outPth}")
                        imgIdx += 1
                    except Exception as exc:
                        stackTrace(exc)
                        print(f"failed to download file_data {part.file_data.file_uri}")
                        
                # debug unhandled parts to catch future API changes
                elif not hasattr(part, "text") or not part.text:
                    print(f"\n[debug] unhandled part type: {part}")
                    
            except Exception as exc:
                stackTrace(exc)
                print(f"failed to process part #{idx1}")
