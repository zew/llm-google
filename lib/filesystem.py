import os
import subprocess
import shutil
import re

from   math    import floor
from   pathlib import Path
from   math    import floor


from   lib.util       import stackTrace



def UNUSED_IGNORE_nanoBananaStuff(client, fileSeq: list, inpPth: Path, nextRsp: Path):
    """
        Nano Banana requires `client.models.generate_images` endpoint.
            It returns `GeneratedImage` objects containing raw image bytes.     
            `genImg` routes to Nano Banana     
    """
    print("Generating image with Nano Banana...")
    try:
        imgPrompt = fileSeq[-1].read_text().strip()
        
        # gemini-3.1-flash-image-preview returned 404. 
        # Using the Generally Available (GA) Nano Banana model.
        # Fallback for Vertex AI if this fails: "imagen-3.0-generate-002"
        imgMdl = "gemini-2.5-flash-image"      
        from   google.genai import types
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



def openInVsCode(filePath):
    try:
        vsCodeExe = shutil.which("code")
        if vsCodeExe is None:
            try:
                vsCodeExe = subprocess.check_output(["which", "code"], text=True).strip()
            except Exception as exc:
                stackTrace(exc)
                vsCodeExe = "code"
        
        subprocess.run([vsCodeExe, str(filePath)])
    except Exception as exc:
        stackTrace(exc)
        print(f"wanted to open vs code with file {filePath}")



def createNewReq(inpPth, nextReqName):
    newReq = inpPth / nextReqName
    validReq = False
    if newReq.exists():
        nt = newReq.read_text()
        if len(nt) >= 8:
            validReq = True
    
    if not validReq:
        print(f"\ncreating empty new req {nextReqName}")
        newReq.write_text("")
        openInVsCode(newReq)
        os._exit(-1)


def recentMdFiles():
    inpDir = Path("inputs")

    pthHighestDir = None
    for idx1, child in enumerate(inpDir.iterdir()):
        if child.is_dir():
            if pthHighestDir is None or child.name > pthHighestDir.name:
                pthHighestDir = child

    if pthHighestDir is not None:
        mdFiles = []
        for idx1, child in enumerate(pthHighestDir.iterdir()):
            if child.is_file() and child.suffix == ".md":
                mdFiles.append(child)

        # sort by the NUMBER in the filename
        def numericKey(pth):
            match = re.search(r"(\d+)", pth.stem)
            if match:
                return int(match.group(1))
            else:
                return 0

        mdFiles.sort(key=numericKey)

        nextIdx = floor(len(mdFiles) / 2)

        nextReq = f"req{nextIdx + 1}.md"
        nextRsp = f"rsp{nextIdx + 1}.md"

        return pthHighestDir, mdFiles, nextReq, nextRsp

    else:
        print("No directories found in", inpDir)
        return None, [], None



def buildSlug(reqFile):
  try:
    reqText = reqFile.read_text()
    words = re.findall(r'\w+', reqText.lower())
    slug = "-".join(words)[:60]  # limit chars
    slug = re.sub(r'[^a-z0-9\-]', '', slug)  # safe for filenames

    firstSubdir = reqFile.parents[len(reqFile.parents)-2]
    secndSubdir = reqFile.parents[len(reqFile.parents)-3]
    memoFile    = firstSubdir / f"{secndSubdir.name}-{slug}.md"
    memoFile.write_text("")
  except Exception as exc:
    stackTrace(exc)
