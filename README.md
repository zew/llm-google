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

* Biographical or coding context
    * Todo: How to switch


* Every chat completion gets a subdir containing requests and responses - `req[C].md` `rsp[C].md`


* Todo: nano banana imaging usage


* Todo: better "mini map" of existing chat completions

* 

