# Chat completion for google LLMs

```bash
    cls && python app.py
    cls && python app.py --new
    cls && python app.py --config=coding
    cls && python app.py --config=bio
    cls && python app.py --config=nano-banana
    cls && python app.py --config=data-cleansing
    cls && python app.py --config=cartoon-heads  --cc=13

    # create summary markdown files in ./chat-completions
    cls && python app.py --summarize
    cls && python app.py --classify

    # include all archived markdown files from same config
    cls && python app.py  --config=family --full-context

```

# Features

* Guidance - tightly control inputs and directions
    * Raw access without legal filters
        * Switch off parental controls and patronizing lecturing
    * Dedicated system prompts per research area - or personal interest area
    * Dedicated file upload
        * Or upload an entire directory of conversations
    * No "automatic changes" - decide every change
    * Specify variance / temperature - majority consensus - vs minority voices
    * Unique: "Grounding" aktuelle Google Search Inhalte einbeziehen.


* Sorting by config

* Summary of chat completion in directory name

* Every chat completion gets a subdir containing requests and responses - `req[C].md` `rsp[C].md`





