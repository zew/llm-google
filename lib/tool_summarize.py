from collections import Counter
import os
import sys
import re
from   pathlib import Path

from   google import genai
from   google.genai import types
import textwrap

from   lib.util import stackTrace
from   lib.filesystem import dirCurrent, pinSuffix
from   lib.llm_ctx import parseReqFrontmatter



def buildSlugExt(reqFile):
  """
   primitive precursor - 
   most frequent words as summary
  """

  try:
    inpPth = reqFile.parent

    firstText = reqFile.read_text()
    words = re.findall(r'[a-z0-9]+', firstText.lower())

    stopWords = {
      "der", "die", "das", "und", "in", "den", "von", "zu", "mit", "ein", "eine",
      "ist", "es", "nicht", "auch", "auf", "fuer", "dass", "sie", "sich", "wie",
      "im", "des", "dem", "wir", "ich", "als", "an", "nach", "nur", "oder", "um",
      "man", "aus", "aber", "wenn", "was", "kann", "mir", "mich", "dir", "dich",
      "the", "to", "and", "a", "of", "in", "is", "it", "you", "that", "he", "was",
      "for", "on", "are", "with", "as", "i", "his", "they", "be", "at", "one",
      "have", "this", "from", "or", "had", "by", "not", "word", "but", "what",
      "some", "we", "can", "out", "other", "were", "all", "there", "when", "up",
      "use", "your", "how", "said", "an", "each", "she", "will", "then", "them",
      "these", "so", "some", "her", "would", "make", "like", "him", "into", "time",
      "has", "look", "two", "more", "write", "go", "see", "number", "no", "way",
      "could", "people", "my", "than", "first", "water", "been", "call", "who",
      "oil", "its", "now", "find", "long", "down", "day", "did", "get", "come",
      "made", "may", "part", "req", "rsp", "md", "python", "code"
    }

    filteredWords = []
    for idx1, word in enumerate(words):
      if word not in stopWords:
        if len(word) > 2:
          filteredWords.append(word)

    wordCounts = Counter(filteredWords)

    topWords = []
    for idx1, item in enumerate(wordCounts.most_common(5)):
      topWords.append(item[0])

    slug = "-".join(topWords)[:54]  # limit chars
    slug = re.sub(r'[^a-z0-9\-]', '', slug)  # safe for filenames

    firstSubdir = reqFile.parents[len(reqFile.parents)-2]
    secndSubdir = reqFile.parents[len(reqFile.parents)-3]
    memoFile    = firstSubdir / f"{secndSubdir.name}-{slug}.md"

    reqFiles = list(inpPth.glob("req*.md"))

    def numericKey(pth):
        # matching optional hyphen and leading zeros for request files
        match = re.search(r"req-?(\d+)", pth.stem, re.IGNORECASE)
        if match:
            return int(match.group(1))
        else:
            return 0

    reqFiles.sort(key=numericKey)

    allReqTexts = []
    for idx1, pth in enumerate(reqFiles):
      allReqTexts.append(pth.read_text())

    memoFile.write_text("\n-----\n".join(allReqTexts))

  except Exception as exc:
    stackTrace(exc)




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


        chatNumStr = f"{chatNum:03d}"
        existing = list(inpDir.glob(f"{chatNumStr}-*.md"))
        if len(existing) == 0:
            existing = list(inpDir.glob(f"{chatNum:02d}-*.md"))
        if len(existing) > 0:
            print(f"\t  summary already exists for {chatNumStr}, skipping.")
            isPinned = chatDir.name.endswith(pinSuffix)
            baseName = chatDir.name[:-len(pinSuffix)] if isPinned else chatDir.name
            if baseName in [chatNumStr, f"{chatNum:02d}"]:
                try:
                    slug = existing[0].stem.split("-", 1)[1] if "-" in existing[0].stem else "summary"
                    # preserving pin suffix when renaming summarized directory
                    newDirName = f"{chatNumStr}-{slug}{pinSuffix}" if isPinned else f"{chatNumStr}-{slug}"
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
                # skipping separate thought sidecar files
                if child.name.endswith(".thoughts.md"):
                    continue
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
            # stripping yaml frontmatter from request files before summarizing
            if mdFile.name.startswith("req"):
                _, txt = parseReqFrontmatter(txt)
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

        summaryFileName = f"{chatNum:03d}-{slug}.md"
        summaryFilePath = inpDir / summaryFileName

        try:
            summaryFilePath.write_text(rspText, encoding="utf-8")
            print(f"saved summary to {summaryFilePath}")
            
            # preserving pin suffix when renaming summarized directory
            isPinned = chatDir.name.endswith(pinSuffix)
            newDirName = f"{chatNum:03d}-{slug}{pinSuffix}" if isPinned else f"{chatNum:03d}-{slug}"
            newDirPath = inpDir / newDirName
            chatDir.rename(newDirPath)
            print(f"renamed directory to {newDirName}")
        except Exception as exc:
            stackTrace(exc)
            print(f"failed to save summary or rename directory for {chatNum:03d}")
