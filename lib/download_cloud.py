# File: lib/download_cloud.py
import sys
import json
import hashlib
import base64
import mimetypes
from   pathlib import Path

# requiring installation of: google-cloud-storage
from   google.cloud import storage
from   google.api_core.exceptions import NotFound

from   lib.util import stackTrace
from   lib.filesystem import dirCloud

def downloadChatFromCloud(bucketName):
    # defining path to service account key file
    # bypassing user OAuth to authenticate directly as machine identity
    keyPth = Path("service_account.json")

    if not keyPth.exists():
        print(f"[download_cloud] missing {keyPth}. Download Service Account JSON key from Google Cloud Console.")
        sys.exit(-1)

    try:
        # initializing GCS client explicitly with service account credentials
        storageClient = storage.Client.from_service_account_json(str(keyPth))
        bkt = storageClient.bucket(bucketName)

        # retrieving all blobs in bucket
        blobList = list(bkt.list_blobs())

        if not blobList:
            print(f"[download_cloud] no files found in bucket {bucketName}.")
            return

        # appending bucketName to outDir to isolate regional data
        # preventing filename collisions between us-central1 and europe-west3
        outDir = dirCloud / bucketName
        outDir.mkdir(parents=True, exist_ok=True)

        print(f"[download_cloud] found {len(blobList)} files in {bucketName}. Downloading...")

        for idx1, blob in enumerate(blobList):
            if idx1 % 20 == 0:
                print(f"\t{idx1:3} of {blob.name} of blobList")

            try:
                # flattening GCS directory structure by replacing slashes with underscores
                # preventing nested directory creation and keeping files in one local folder
                safeName = blob.name.replace("/", "_")
                outPth = outDir / safeName

                # downloading raw bytes from GCS to local file system
                blob.download_to_filename(str(outPth))

            except Exception as exc:
                stackTrace(exc)
                print(f"[download_cloud] failed to download blob {blob.name}")

    except NotFound as exc:
        stackTrace(exc)
        print(f"[download_cloud] bucket '{bucketName}' does not exist. Provide the exact bucket name (e.g., cloud-ai-platform-...).")
        sys.exit(-1)
    except Exception as exc:
        stackTrace(exc)
        print("[download_cloud] unexpected error during GCS synchronization")
        sys.exit(-1)


def processDownloaded(outDir):
    seenMd5 = set()
    threads = {}

    if not outDir.exists():
        print(f"[download_cloud] directory {outDir} does not exist. Cannot process files.")
        return

    fileList = list(outDir.iterdir())
    for idx1, pth in enumerate(fileList):
        if idx1 % 20 == 0:
            print(f"\t{idx1:3} of {pth.name} of fileList")

        if not pth.is_file():
            continue

        try:
            contentStr = pth.read_text(encoding="utf-8").strip()

            # deleting files that are completely empty or contain only an empty JSON object
            if not contentStr or contentStr == "{}":
                pth.unlink()
                continue

            isJson = False
            jsonObj = None

            # checking for JSON structure to avoid throwing exceptions on plain text files
            # this prevents console spam for files that are legitimately just text
            if contentStr.startswith("{") and contentStr.endswith("}"):
                try:
                    jsonObj = json.loads(contentStr)
                    isJson = True
                except Exception as exc:
                    stackTrace(exc)
                    print(f"[download_cloud] {pth.name} looks like JSON but failed to parse")

            # renaming files based on their actual content type
            if isJson and pth.suffix != ".json":
                newPth = pth.with_suffix(".json")
                pth.rename(newPth)
                pth = newPth
            elif not isJson and pth.suffix != ".txt":
                newPth = pth.with_suffix(".txt")
                pth.rename(newPth)
                pth = newPth

            # formatting JSON with 2 spaces indentation and updating contentStr for hashing
            # this normalizes the file content so identical JSON with different whitespace yields the same MD5
            if isJson and jsonObj:
                try:
                    contentStr = json.dumps(jsonObj, indent=2, ensure_ascii=False)
                    pth.write_text(contentStr, encoding="utf-8")
                except Exception as exc:
                    stackTrace(exc)
                    print(f"[download_cloud] failed to format JSON for {pth.name}")

            # calculating MD5 checksum to identify and delete exact duplicates
            # this handles files that have different names but identical content
            fileHash = hashlib.md5(contentStr.encode("utf-8")).hexdigest()
            if fileHash in seenMd5:
                pth.unlink()
                continue
            seenMd5.add(fileHash)

            # grouping chat stages by extracting the very first user message
            # this allows us to identify all files belonging to the same conversation thread
            if isJson and jsonObj:
                try:
                    contents = jsonObj.get("structured_prompt", {}).get("prompt_message", {}).get("contents", [])
                    if contents and len(contents) > 0:
                        firstMsg = contents[0]
                        parts = firstMsg.get("parts", [])
                        if parts and len(parts) > 0:
                            firstText = parts[0].get("text", "")
                            if firstText:
                                if firstText not in threads:
                                    threads[firstText] = []
                                threads[firstText].append((pth, len(contents)))
                except Exception as exc:
                    stackTrace(exc)
                    print(f"[download_cloud] failed to parse contents array for {pth.name}")

        except Exception as exc:
            stackTrace(exc)
            print(f"[download_cloud] failed to process file {pth.name}")

    # iterating over grouped threads to delete previous stages
    threadItems = list(threads.items())
    for idx1, tpl in enumerate(threadItems):
        if idx1 % 20 == 0:
            print(f"\t{idx1:3} of thread groups of threadItems")

        firstText, fList = tpl

        # if a thread has multiple files, it means we downloaded previous stages of the same chat
        if len(fList) > 1:
            # sorting the list of tuples by the number of messages (index 1) in descending order
            fList.sort(key=lambda x: x[1], reverse=True)

            # keeping the first file (longest conversation) and deleting the rest
            for pth, msgCount in fList[1:]:
                if pth.exists():
                    try:
                        pth.unlink()
                    except Exception as exc:
                        stackTrace(exc)
                        print(f"[download_cloud] failed to delete previous stage file {pth.name}")


def unpackChats(inDir, outDir):
    inDir  = Path(inDir)
    outDir = Path(outDir)

    if not inDir.exists():
        print(f"[unpackChats] input directory {inDir} does not exist.")
        return

    outDir.mkdir(parents=True, exist_ok=True)

    # pre-scanning output directory to find existing sequence prefixes
    # this allows us to skip already processed files and respect manual directory renames (e.g., "0005-my-remark")
    existingPrefixes = set()
    dirList = list(outDir.iterdir())
    for idx1, dPth in enumerate(dirList):
        if dPth.is_dir():
            prefix = dPth.name[:4]
            if prefix.isdigit():
                existingPrefixes.add(prefix)

    fileList = list(inDir.rglob("*.json"))

    # sorting by filesize to ensure reproducible ordering
    fileList.sort(key=lambda p: p.stat().st_size)

    for idx1, pth in enumerate(fileList):
        if idx1 % 20 == 0:
            print(f"\t{idx1:3} of {pth.name} of fileList")

        # generating sequential directory name based on sorted order
        seqStr = f"{idx1 + 1:04d}"
        
        # skipping if this sequence number was already unpacked
        # ensuring idempotency and preventing overwrites of user-modified files
        if seqStr in existingPrefixes:
            continue

        try:
            cntStr = pth.read_text(encoding="utf-8").strip()
            if not cntStr:
                continue

            jsonObj = json.loads(cntStr)

            chatDir = outDir / seqStr
            chatDir.mkdir(parents=True, exist_ok=True)

            # extracting config data while ignoring unneeded keys
            cfg = {}
            structPrompt = jsonObj.get("structured_prompt", {})
            promptMsg    = structPrompt.get("prompt_message", {})

            if "model" in promptMsg:
                cfg["model"] = promptMsg["model"]

            sysInst = jsonObj.get("system_instruction", {})
            if "parts" in sysInst:
                sysParts = sysInst["parts"]
                if len(sysParts) > 0 and "text" in sysParts[0]:
                    cfg["system_instruction"] = sysParts[0]["text"]


            # extracting generation_config from root or prompt_message
            # checking both locations to handle variations in export formats
            if "generation_config" in jsonObj:
                cfg["generation_config"] = jsonObj["generation_config"]
            elif "generation_config" in promptMsg:
                cfg["generation_config"] = promptMsg["generation_config"]

            # extracting tools from root or prompt_message
            if "tools" in jsonObj:
                cfg["tools"] = jsonObj["tools"]
            elif "tools" in promptMsg:
                cfg["tools"] = promptMsg["tools"]

            cfgPth = chatDir / "config.json"
            cfgPth.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")

            # extracting chat messages
            contents = promptMsg.get("contents", [])
            reqIdx = 1
            rspIdx = 1

            for idx2, content in enumerate(contents):
                role = content.get("role", "")
                parts = content.get("parts", [])

                textParts = []
                fileIdx   = 1
                
                for idx3, part in enumerate(parts):
                    # skipping thought blocks as requested
                    if part.get("thought", False):
                        continue
                        
                    # checking for unhandled keys to prevent silent data loss on new API features
                    for key in part.keys():
                        if key not in [
                                "text", 
                                "file_data", 
                                "inline_data", 
                                "thought", 
                                "thought_signature", 
                                "function_call",
                            ]:
                            print(f"\t   unhandled part key found: '{key}' in file {pth.name}")
                    
                    if "text" in part:
                        textParts.append(part["text"])
                        
                    if "file_data" in part:
                        # extracting embedded file resources to prevent silent data loss
                        # formatting as markdown link to preserve context of the attachment
                        fData = part["file_data"]
                        fUri  = fData.get("file_uri", "")
                        fName = fData.get("display_name", "unknown_file")
                        fMime = fData.get("mime_type", "unknown/mime")
                        textParts.append(f"[{fName} ({fMime})]({fUri})")
                        
                    if "inline_data" in part:
                        inlineData = part["inline_data"]
                        mimeType   = inlineData.get("mime_type", "")
                        b64Data    = inlineData.get("data", "")
                        
                        # resolving file extension from mime type
                        ext = mimetypes.guess_extension(mimeType)
                        if not ext:
                            print(f"[unpackChats] unknown mime-type encountered: '{mimeType}' in file {pth.name}")
                            # defaulting to .bin for unknown mime types to ensure data is saved
                            ext = ".bin"
                            
                        # determining prefix based on role to match the markdown filename
                        prefix = "req" if role == "user" else "rsp"
                        msgIdx = reqIdx if role == "user" else rspIdx
                        
                        fileName = f"{prefix}{msgIdx}_{fileIdx}{ext}"
                        filePth  = chatDir / fileName
                        
                        try:
                            # decoding base64 string into raw bytes and saving to disk
                            bData = base64.b64decode(b64Data)
                            filePth.write_bytes(bData)
                            
                            # embedding a reference in the markdown so the image/file context is kept
                            textParts.append(f"![{fileName}]({fileName})")
                        except Exception as exc:
                            stackTrace(exc)
                            print(f"[unpackChats] failed to decode and save inline_data in file {pth.name}")
                            
                        fileIdx += 1
                        
                    if "function_call" in part:
                        # extracting tool invocations to preserve the model's external actions
                        # formatting as a markdown code block for readability
                        funcCall = part["function_call"]
                        funcName = funcCall.get("name", "unknown_function")
                        funcArgs = funcCall.get("args", {})
                        
                        argsStr = json.dumps(funcArgs, indent=2, ensure_ascii=False)
                        callStr = f"**Function Call**: `{funcName}`\n```json\n{argsStr}\n```"
                        textParts.append(callStr)


                # joining multiple text parts into a single markdown string
                fullText = "\n\n".join(textParts)

                if role == "user":
                    mdPth = chatDir / f"req{reqIdx}.md"
                    mdPth.write_text(fullText, encoding="utf-8")
                    reqIdx += 1
                elif role == "model":
                    mdPth = chatDir / f"rsp{rspIdx}.md"
                    mdPth.write_text(fullText, encoding="utf-8")
                    rspIdx += 1

        except Exception as exc:
            stackTrace(exc)
            print(f"[unpackChats] failed to process file {pth.name}")