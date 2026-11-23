# Chat completion for google LLMs

## Python setup


```bash
uv pip install --system -U google_genai


taskkill /F /IM python.exe


#  GOOGLE_CLOUD_API_KEY is saved via
gcloud auth application-default login
# C:\users\pbu\AppData\Roaming\gcloud\application_default_credentials.json

```


Some parameters can be specified in `config.json` 

```json
{
    "temperature":     0.5,
    "use_url_context": true,
    "grounding":       false,
}
```

Grounding can be overriden (activated) on per request using command line parameters. See below.



```bash
    # start new chat completion, opening req01.md
    cls && python app.py --new
    # request most recent req[XX].md - or create empty new one
    cls && python app.py


    cls && python app.py --config=coding
    cls && python app.py --config=bio
    cls && python app.py --config=family


    # image tasks - try on clothes - create transcript from cartoon images - "concept art
    cls && python app.py --config=image-creation
    cls && python app.py --config=cartoon-heads  --cc=13


    # modifiers
    # ======================

    # enable "grounding" of results with google search
    cls && python app.py --config=coding  --grounding

    # include all archived markdown files from same config for a wide discussion
    cls && python app.py --config=family --full-context

    # create summary in directory name - and markdown  files in ./chat-completions
    cls && python app.py --summarize


    # organizers
    # ======================

    # move into subfolders of archive based on topic
    cls && python app.py --classify
    
    
    # specials - extras
    # ======================

    # download server side chat completions ot chat-compl-cloud
    #   excluded from git repo
    #  https://console.cloud.google.com/storage/browser?project=tec-news&prefix=&forceOnBucketsSortingFiltering=true&bucketType=live
    cls && python app.py --cloud_download cloud-ai-platform-88d13eb7-2ecc-4a9d-8de3-f7e9e7a1f80f

    cls && python app.py --cloud_process cloud-ai-platform-88d13eb7-2ecc-4a9d-8de3-f7e9e7a1f80f

    # json files from above are written as markdown files to chat-compl-cloud-unpacked
    cls && python app.py --unpack




```

## File uploads

* HTML, JavaScript, Python, CSS and CSV
    * All files in `chat dir` and its subtree
    * Skipping `./extracted_blocks_`  and   `./input_helpers`


* PDF, Markdown
    * All files in subdir `./context` and its subtree

* JPG, PNG
    * All files in `chat dir`, only direct children
    * Skipping `./output*`



# Features

* Improving guidance
    * Tightly control thought directions
    * Tightly control input

    * Enable raw access to models
        * No legal filters
        * No lectures on "consult your doctor..." or "dont use matches in gas tanks"
        * Switch off parental controls

    * Dedicated system prompts per research area - or personal interest area
        * Grow and fine-tune as you progress

    * Dedicated but comfortable file upload
        * You choose, which parts of your research project you submit
        * Comfortable
            * All python files in folder tree
            * All HTML, JS or CSS files in folder tree

    * Optionally: Upload topic history directory of conversations
      (for wide ranging inquiries)


* Everything on _your_ hard disk, everything in _text_ files or images

* `Almost` vendor independent

* Every chat completion gets a subdirectory
   containing requests and responses - `req[C].md` `rsp[C].md`

* No "automatic" changes to your texts or code
    * You should check and decide _every_ change
    * Using VS Code Diff view from the IT world

* Specify variance / temperature
    * Want majority consensus - or want minority voices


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




## git clean up

remove a directory from all git commits

```bash
python -m git_filter_repo --analyze

python -m git_filter_repo --invert-paths --path chat-compl-archive-2
python -m git_filter_repo --invert-paths --path chat-compl-archive-2-unpacked
python -m git_filter_repo --invert-paths --path inputs
```
