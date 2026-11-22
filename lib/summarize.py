import os
import sys
import re
from   pathlib import Path

from   google import genai
from   google.genai import types
import textwrap

from   lib.util import stackTrace
from   lib.filesystem import dirCurrent


def createSummaries():

    inpDir = dirCurrent
    if not inpDir.exists():
        return

    print("\tcreating client...", end=" ")
    client = genai.Client(
        vertexai=True,
        api_key=os.environ.get("GOOGLE_CLOUD_API_KEY"),
    )
    print("done")

    for idx1, chatDir in enumerate(inpDir.iterdir()):
        if not chatDir.is_dir():
            continue

        try:
            match = re.match(r"^(\d+)", chatDir.name)
            if not match:
                continue
            chatNum = int(match.group(1))
        except Exception as exc:
            stackTrace(exc)
            print(f"\t  skipping dir {chatDir.name}")
            continue


        existing = list(inpDir.glob(f"{chatNum:02d}-*.md"))
        if len(existing) > 0:
            print(f"\t  summary already exists for {chatNum:02d}, skipping.")
            if chatDir.name == f"{chatNum:02d}":
                try:
                    slug = existing[0].stem.split("-", 1)[1] if "-" in existing[0].stem else "summary"
                    newDirName = f"{chatNum:02d}-{slug}"
                    newDirPath = inpDir / newDirName
                    chatDir.rename(newDirPath)
                    print(f"\t  renamed directory to {newDirName}")
                except Exception as exc:
                    stackTrace(exc)
                    print(f"failed to rename existing directory {chatDir.name}")
            continue


        mdFiles = []
        for idx2, child in enumerate(chatDir.iterdir()):
            if child.is_file() and child.suffix == ".md":
                mdFiles.append(child)

        def numericKey(pth):
            match = re.search(r"(\d+)", pth.stem)
            if match:
                return int(match.group(1))
            else:
                return 0

        mdFiles.sort(key=numericKey)

        if len(mdFiles) == 0:
            continue

        chatContent = []
        for idx3, mdFile in enumerate(mdFiles):
            txt = mdFile.read_text(encoding="utf-8").strip()
            if txt != "":
                chatContent.append(f"--- {mdFile.name} ---\n{txt}")

        fullText = "\n\n next chapter \n\n".join(chatContent)

        prompt = f"""
            Summarize following chat completion dialogue

            1. Provide exactly three lines (approx. 180 chars) of executive summary 
                concentrating on the PURPOSE and USEFULNESS of the chat completion.
            
            2. Provide up to three terse bullet points for each chapter.  
              Avoid filler words, vague adjectives, intensifiers, hedging, redundancy, and generic phrasing.
              No headline - just the bullet points.
            
            3. On the very last line, summarize the summary in lower-case ASCII only, 
            maximum 50 characters, replacing spaces with hyphens. No other text on the last line.
            

            f"{fullText}"        
        """

        prompt = textwrap.dedent(prompt)


        cnts = [
            types.Content(
                role="user",
                parts=[
                    types.Part.from_text(text=prompt)
                ]
            )
        ]

        cfg = types.GenerateContentConfig(
            temperature=0.1,
            top_p=0.95,
            max_output_tokens=8192,
        )

        print(f"generating summary for {chatNum:02d}...")
        rspText = ""
        try:
            for chunk in client.models.generate_content_stream(
                model="gemini-3.1-flash-lite",
                config=cfg,
                contents=cnts,
            ):
                if chunk.text is not None:
                    rspText += str(chunk.text)
                    print(chunk.text, end="")
        except Exception as exc:
            stackTrace(exc)
            print(f"failed to generate summary stream for {chatNum:02d}")
            continue

        print("\n")

        lines = rspText.strip().split("\n")
        lastLine = lines[-1].strip()
        lastLine = re.sub(r'[^a-z0-9\-]', '', lastLine.lower())
        slug = lastLine[:50]

        if slug == "":
            slug = "summary"

        summaryFileName = f"{chatNum:02d}-{slug}.md"
        summaryFilePath = inpDir / summaryFileName

        try:
            summaryFilePath.write_text(rspText, encoding="utf-8")
            print(f"saved summary to {summaryFilePath}")
            
            newDirName = f"{chatNum:02d}-{slug}"
            newDirPath = inpDir / newDirName
            chatDir.rename(newDirPath)
            print(f"renamed directory to {newDirName}")
        except Exception as exc:
            stackTrace(exc)
            print(f"failed to save summary or rename directory for {chatNum:02d}")

