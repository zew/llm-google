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
   containing requests, responses, and extracted reasoning - `req-01.md`, `rsp-01.md`, `rsp-01.thoughts.md`

* No "automatic" changes to your texts or code
    * Code blocks from responses are extracted to `./extracted_blocks_*`
    * You _decide_ _every_ change
    * Use `VS Code Diff` view

* Specify variance / temperature and thinking level
    * Want majority consensus - or want minority voices
    * Optional higher thinking level for Turn 1 (`thinking_level_first`), lower default for Turn 2+
    * Per-turn YAML frontmatter overrides in `req-XX.md`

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
    * Append `--pin` to a chat directory name in `current/` to keep it in `archive/<config>/` (included in `--full-context`)
    * Non-pinned chats are archived into `archive/<config>/chaff/` (ignored by `--full-context`)



## Image creation

Compare https://flow.google.com

Text-to-image and image editing using Google's `gemini-nano-banana-3` model (requires `google-genai >= 3.8.0`).

Character maps etc. Do _three_ to _four_ images
  * 1 clean turnaround sheet (front / 3/4 / back) for proportions and outfit continuity.
  * 3 high-res single images (clean face close-up, key expression/angle, or specific prop/garment detail).

Outputs are saved into `./extracted_images/` with extensions derived from the API response MIME type (`.png`, `.jpg`, `.svg`).

### Config options

* `image_size`: `1K`, `2K` (default), `4K`, `8K`, or custom `WIDTHxHEIGHT` (`512x512` to `2048x2048`).

* `image_aspect_ratio`: `null` (auto from prompt / preserves input ratio) 
        or one of 14 presets (`1:1`, `2:3`, `3:2`, `3:4`, `4:3`, `4:5`, `5:4`, `1:4`, `4:1`, `1:8`, `8:1`, `9:16`, `16:9`, `21:9`). 
        Automatically omitted when using custom `WIDTHxHEIGHT`.

* `image_background`: Output background — `AUTO` (model decides), `TRANSPARENT` (RGBA PNG cutout; requires `image/png`), or `OPAQUE`.

* `thinking_level`: `"MINIMAL"`, `"MEDIUM"` (default), or `"HIGH"` (optional `thinking_level_first` for Turn 1).

* `max_upload_kb`: Increased (e.g. `2048` = 2 MB) in image profiles to allow multi-photo reference uploads.


* Note: `temperature`, `top_p`, and `top_k` are omitted automatically.


### Editing selections / layers

* Semantic object targeting: Soft targeting (e.g. *"change the chair to red leather"*) is prompt-driven,  
or guided by drawing visual red-box markup directly on the input image.

* Drawing a rough red box/markup on the image

* Layer decomposition: Splitting a flat image into 3–6 full-canvas RGBA PNG layers 
    ask for it in `req-XX.md`, no extra config flag required.

    ```markdown
        Decompose this image into separate full-canvas PNG layers aligned to the original pixel grid: Layer 0 as a clean opaque inpainted background with foreground objects removed, followed by separate transparent RGBA layers for [OBJECT 1], [OBJECT 2], [TEXT].
    ```

    * Then upload with annotation `Part.image_metadata` telling the API which pixels are allowed to change.
        1. Image `reference_type="BASE_IMAGE"`.
        2. A same-resolution black-and-white PNG you painted marked with `reference_type="MASK"`  
                white pixels = editable region, 
                black pixels = locked/untouched pixels.


    * Hard mask editing (`[stem]-mask.png`): Place `[stem]-mask.png` next to the base image (`[stem].png`/`.jpg`) or inside `./extracted_images/`.
        * Base image is automatically tagged `reference_type="BASE_IMAGE"` and mask as `reference_type="MASK"`.
        * RGBA/LA PNGs with transparency (e.g. from layer decomposition) have their alpha channel binarized (`>= 128` = white/edit, `< 128` = black/locked) into a lossless binary PNG on upload.
        * Opaque grayscale/RGB masks (e.g. hand-painted) have luminance thresholded at `128`.
        * Constraints: base image must be opaque, mask dimensions must match base image, at most 1 mask per turn,  
           `image_size` capped at `2K`, incompatible with `image_svg_layering`, and `system_instruction` is omitted automatically.


### SVG layers

* `image_svg_layering`: `false` (default) or `true` (`task="SVG_LAYERING"`).  
   Generates an editable layered `.svg` with live `<text>` plus a flattened `.png` preview.  
   Single-turn only, disables grounding, takes several minutes, and bills each embedded raster layer separately.
    * Speed: several minutes.
    * Cost:  each embedded raster layer cost extra
    * Single-turn only
    * Use case: posters and infographics with editable `<text>` elements — not for photographs or virtual try-on.


### Multi-turn image generation (`previous_interaction_id`)

`gemini-nano-banana-3` uses Google's server-side Interactions API. Turn 1 uploads your base images (e.g. character map); each `rsp-XX.md` stores its `interaction_id` in YAML frontmatter. Turn 2+ automatically chains onto the previous turn without re-uploading Turn 1 assets.

#### Per-turn situative images (`./turns/req-XX/`)

To introduce new reference images on Turn 2+ (e.g. a specific background, communication partner, or edit mask), place them in a folder matching the request stem:

```text
01/
    context/            # Turn 1 base assets (character map, docs)
    turns/
        req-02/         # uploaded ONLY with req-02.md
            cafe.jpg
            partner.png
        req-03/         # uploaded ONLY with req-03.md
    req-01.md
    rsp-01.md
    rsp-01.thoughts.md
    req-02.md
```

Each uploaded image is prefixed with its relative path (`Attached image \`turns/req-02/cafe.jpg\`:`), so reference it directly in `req-02.md` (e.g. *"Place the character from Turn 1 into `turns/req-02/cafe.jpg`, talking to the person in `turns/req-02/partner.png`"*). Hard mask pairing (`[stem]-mask.png`) works inside `turns/req-XX/` as well.


#### Branching / cutting scene bleed (YAML frontmatter override)

By default, `req-03.md` chains onto `rsp-02.md`. To start a fresh scene from the Turn 1 character map without carrying over Turn 2's background or partner, add an optional YAML frontmatter block at the top of `req-03.md` (never edit `rsp-XX.md`):

```markdown
---
parent: rsp-01.md
thinking_level: HIGH
---
Place the character from Turn 1 in the forest shown in `turns/req-03/forest.jpg`.
```

You can also specify a raw ID directly via `parent_interaction_id: <id>`. The frontmatter is stripped before sending the prompt, and the resulting `rsp-03.md` records `previous_interaction_id` for traceability.



## File uploads

Files are attached to the latest message only.  
Total upload size is limited by `max_upload_kb` in config (default 512 kB for text/coding, 
higher for image profiles; exits if exceeded).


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
Model reasoning summaries (when returned) are saved into `rsp-XX.thoughts.md` and excluded from subsequent chat history.



## Workspace layout

Data directories live _outside_ _this_ git repository in `../llm-chats/` and are initialized automatically on first run (from `./configs-seed/`):

```text
../llm-chats/
    configs/          # _default.json + per-topic config and system prompt
    current/          # active chat directories (01/, 02/, ...)
    archive/          # older  chats grouped by config name
        <config>/     # pinned high-value chats (loaded by --full-context)
            chaff/    # non-pinned chats (ignored by --full-context)
    cloud/            # downloaded Vertex AI Studio buckets
```


## Configuration

Global defaults are defined in `../llm-chats/configs/_default.json` (seeded from `configs-seed/_default.json`). Per-topic profiles (`<name>.json` and system prompt `<name>.md`) override these defaults:

```json
{
    "model":                "gemini-4-neon",
    "thinking_level_first": "HIGH",
    "thinking_level":       "MEDIUM",
    "temperature":          0.05,
    "response_format":      "text/plain",
    "grounding":            false,
    "use_url_context":      false,
    "use_full_context":     false,
    "is_nano_banana":       false,
    "top_p":                0.95,
    "top_k":                1
}
```

Note 1: `is_nano_banana` is for image creation tasks.

Note 2: `thinking_level_first` is optional; when set, it applies to Turn 1 (`req-01.md`) while `thinking_level` is used for Turn 2+.

Note 3: top_p and top_k seem to be obsolete.

Each chat directory stores its active profile name in `set.cfg`.  

Grounding and full-context can also be activated per request via command line parameters. See below.


### Per-turn overrides (YAML frontmatter)

Any `req-XX.md` (both text chats and Nano Banana) can start with an optional YAML frontmatter block to override turn-specific parameters without modifying the JSON profile:

```markdown
---
thinking_level: HIGH
model: gemini-4-carbon
temperature: 0.2
grounding: true
use_url_context: false
---
Your prompt starts here.
```

Any key present in the loaded JSON config (`_default.json` + `<profile>.json`) can be overridden via YAML frontmatter, plus `parent` and `parent_interaction_id` for Nano Banana. Unknown keys cause an immediate exit. Frontmatter blocks are stripped automatically from both the active prompt and all historical `req-XX.md` files when building chat history.

Allowed keys: `thinking_level`, `temperature`, `model`, `grounding`, `use_url_context`, `max_upload_kb`, `image_size`, `image_aspect_ratio` (alias `aspect_ratio`), `image_background` (alias `background`), `image_svg_layering` (alias `svg_layering`), `image_output_mime_type` (alias `output_mime_type`), plus `parent` and `parent_interaction_id` for Nano Banana. Frontmatter blocks are stripped automatically from both the active prompt and all historical `req-XX.md` files when building chat history.



## Usage

```bash

# if previous stuff hangs
taskkill /F /IM python.exe


python app.py            # continue current chat
python app.py -c bio     # new dialog - config "bio"
python app.py -c         # new dialog - config "coding"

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

# include archived markdown files from ../llm-chats/archive/<config> (excluding chaff/) for a wide discussion
python app.py --config=family --full-context

# create summary in directory name - and markdown files in ../llm-chats/current
python app.py --summarize


# organizers
# ======================

# move older chats (keeping 2 newest) into ../llm-chats/archive/<config>
# --pin=ignore   (default) keeps --pin directories in current/
# --pin=include  also moves --pin directories to archive/<config>/ (suffix stripped)
# --pin=withdraw moves previously archived pinned directories back to current/ (restores --pin)
python app.py --classify
python app.py --classify --pin=include
python app.py --classify --pin=withdraw

# inspect chat directories for missing set.cfg/req-01.md/rsp-01.md and identical/prefix-matching turns
python app.py --check

```



## Setup

Assuming you already have Python >= 3.13.xx
Assuming `uv` - you can also use `pip`, `anaconda` or whatever


```bash
uv python install 3.14 --default
uv python update-shell
```


```bash
uv pip install --system --break-system-packages -U google_genai google-cloud-storage 
uv pip install --system --break-system-packages -U httpx markitdown pymupdf pillow pyyaml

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




