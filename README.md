# Chat completion for Google LLMs

* Fast, cheap and capable Google Gemini LLMs

* Command line tool 

* Everything stored in folders and markdown files

* VS Code as editor - 
    * no "agent", no "plugin", no "extension"

* Requires Google Cloud account and API key

# Features

* Vendor _dependent_ - Google LLM python API

* _Upload only the files you want_
    * Save input tokens

* Pay as you go - no f------ subscription

* Daily cost control:  
  https://console.cloud.google.com/billing/[your gloud id]?project=[your project]

* Preferred access - no f------ "quota exceeded" messages

* Raw access
    * No legal filters
    * No parental controls
    * No lecturing "consult your doctor before breathing..." 

* Dedicated system prompts per research area  
    * Grow and fine-tune as you progress

* File upload comfortable
    * You choose, which parts of your research project you submit
    * Code, text, PDF, and Office files in `./context` folder tree
    * Images anywhere in the chat folder tree
    * Powerpoint and Excel are pre-converted

* Upload entire directories of previous conversations
    (for wide ranging inquiries)

* Everything on _your_ hard disk, everything in _text_ files or images

* Every chat completion gets a subdirectory
   containing requests and responses - `req-01.md` `rsp-01.md`

* No "automatic" changes to your texts or code
    * Code blocks from responses are extracted to `./extracted_blocks_*`
    * You _decide_ _every_ change
    * Use `VS Code Diff` view

* Specify variance / temperature and thinking level
    * Want majority consensus - or want minority voices

* See token usage, cost breakdown and processing time

* Allow URL access
    * Reduces privacy (but additional revelation is small)
    * Useful when evaluating ebay offerings
    * Dentist evaluations
    * Amazon reviews
    * Evaluating multi-page infos

* "Grounding" - include current Google Search results contents into the thinking.
    * Reduces privacy
    * Only on Google Gemini AI
    * Helpful for policy research (recent pension debate)
    * Helpful for purchasing decisions (current products and offerings)
    * _Required_ for many coding requests - avoid outdated code


* Extract document data into a table (so called "json schema tool")
    * Imagine this [children toy](https://www.amazon.de/dp/B0GX6H651J)
    * The `JSON schema` verbally describes the shapes
    * The LLM allocates the numbers found into the correct holes

* Summary of chat completion in directory name

* Sorting by config



## Image creation

Text to image creating - using Google's `nano banana` family of models.

See example config for details.


## File uploads

Files are attached to the latest message only. Total upload size is limited to **500 kB** (exits if exceeded). 

* All files in `./context` and its subtree.  
  Skipping `extracted_blocks_*` and `extracted_images`
    * Text files `md`, `txt` 
    * Data and config files `csv`, `tsv`, `json`, `yaml`, `xml`, `lss`, `mod`,`sum`
    * HTML stuff  `html`, `css`, 
    * Code file   `js`, `sh`, `py`, `go`, 
    * Office documents (`docx`, `pptx`, `xlsx`)
        * Automatically converted to Markdown via `markitdown`
    * PDF (`pdf`) - uploaded as binary

* Images (`jpg`, `jpeg`, `png`)
    * All files in `chat dir` and subtree

Code blocks in responses are automatically extracted into `./extracted_blocks_<rsp-stem>/`.  
Generated images are saved into `./extracted_images/`.



## Workspace layout

Data directories live _outside_ _this_ git repository in `../llm-chats/` and are initialized automatically on first run (from `./configs-seed/`):

```text
../llm-chats/
    configs/          # _default.json + per-topic config and system prompt
    current/          # active chat directories (01/, 02/, ...)
    archive/          # older  chats grouped by config name
    cloud/            # downloaded Vertex AI Studio buckets
```


## Configuration

Global defaults are defined in `../llm-chats/configs/_default.json` (seeded from `configs-seed/_default.json`). Per-topic profiles (`<name>.json` and system prompt `<name>.md`) override these defaults:

```json
{
    "model":            "gemini-4-neon",
    "thinking_level":   "MEDIUM",
    "temperature":      0.05,
    "response_format":  "text/plain",
    "grounding":        false,
    "use_url_context":  false,
    "use_full_context": false,
    "is_nano_banana":   false,
    "top_p":            0.95,
    "top_k":            1
}
```

Note 1: `is_nano_banana` is for image creation tasks.

Note 2: top_p and top_k seem to be obsolete.

Each chat directory stores its active profile name in `set.cfg`.  

Grounding and full-context can also be activated per request via command line parameters. See below.



## Usage

```bash

# if previous stuff hangs
taskkill /F /IM python.exe


# start new chat completion, creating context/ and opening req-01.md
python app.py --new
# request most recent req-[XX].md - or create empty new one
python app.py


python app.py --config=coding
python app.py --config=bio
python app.py --config=family


# image tasks - try on clothes - create transcript from cartoon images - "concept art"
python app.py --config=image-creation
python app.py --config=cartoon-heads  --cc=13


# modifiers
# ======================

# enable "grounding" of results with google search
python app.py --config=coding  --grounding

# include all archived markdown files from ../llm-chats/archive/<config> for a wide discussion
python app.py --config=family --full-context

# create summary in directory name - and markdown files in ../llm-chats/current
python app.py --summarize


# organizers
# ======================

# move older chats (keeping 2 newest) into ../llm-chats/archive/<config>
python app.py --classify


```



## Setup

Assuming you already have Python >= 3.13.xx
Assuming `uv` - you can also use `pip`, `anaconda` or whatever


```bash
uv python install 3.14 --default
uv python update-shell
```


```bash
uv pip install --system                         -U google_genai markitdown google-cloud-storage httpx
uv pip install --system --break-system-packages -U google_genai markitdown google-cloud-storage httpx
uv pip install --system --break-system-packages -U playwright
uv pip install --system --break-system-packages -U playwright 
uv run --no-project --with playwright python -m playwright install chromium

#  GOOGLE_CLOUD_API_KEY env var is used for Vertex AI API calls
#  gcloud ADC login:
gcloud auth application-default login
# C:\users\[your username]\AppData\Roaming\gcloud\application_default_credentials.json

#  Cloud bucket download (--cloud_download) requires:
#  service_account.json in repo root
```




### Special

* _Browser based_ chat completions 

    * https://console.cloud.google.com/agent-platform/studio/multimodal

* Download those chat completions to ../llm-chats/cloud/<bucket>

* requires service_account.json  
    https://console.cloud.google.com/storage/browser?project=tec-news&prefix=&forceOnBucketsSortingFiltering=true&bucketType=live


```python

python app.py --cloud_download [bucket-name - for instance cloud-ai-platform-88d13eb7-2ecc-4a9d-8de3-f7e9e7a1f80f]
python app.py --cloud_process  [bucket-name]

# json files from above are written as markdown files to ../llm-chats/cloud-unpacked
python app.py --unpack


```




