# Ko Ko AI Studio

[![Ko Ko AI Studio interface with the system monitor, chat workspace, three activity rings, and model library](docs/dashboard-layout.svg)](https://thuyakoko.github.io/KO-KO-LOCAL-AI-STUDIO/)

**[Open the dashboard preview](https://thuyakoko.github.io/KO-KO-LOCAL-AI-STUDIO/)** · Sample readings

A local chat interface for **DeepSeek R1 (`deepseek-r1:7b`)** and **Llama 3.2 (`llama3.2:latest`)**.

Includes separate Chat, Projects, and **Research Analysis Guide** workspaces. Research follows the supplied research-methodology instructions and supports the researcher's Python, R, or SPSS choice with English guidance.

The dashboard samples CPU load, model GPU memory and network traffic every four seconds. For a full layout preview, open `docs/dashboard.html` after downloading the project. The preview uses sample readings. Run the app for live measurements and chat.

## Start

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
ollama serve
```

If Ollama is already running, skip `ollama serve`. In another terminal, install the models you want:

```sh
ollama pull deepseek-r1:7b
ollama pull llama3.2:latest
```

Then start the app from this folder:

```sh
.venv/bin/python Ai_agent.py
```

Open http://127.0.0.1:8000. Use the model picker above the chat to choose the model for your next reply. Refresh model availability with the ↻ button after installing a model. Llama 3.2 is selected by default; DeepSeek R1 remains available in the picker.

## Features

- Streaming answers, stop generation, and regenerate the last answer.
- Markdown headings, lists, tables, links, and syntax-highlighted code blocks.
- Copy individual code blocks or a complete message (as Markdown text).
- Collapsible model reasoning, including DeepSeek's legacy `<think>` output.
- Conversation history, local conversation search, and deletion.
- Model switching within a conversation; each answer identifies its model.
- Responsive mobile sidebar, light/dark theme, and multiline input.
- Enter sends; Shift+Enter adds a line; Cmd/Ctrl+K opens a new chat.

Chats and the theme are stored in this browser's local storage. Clearing browser data removes saved chats. There is no account sync. The latest 30 nonempty messages are sent to the selected model for follow-up context. Large conversations or individual messages may hit request limits; start a new chat when prompted. Actual context retention and generation speed also depend on the model and hardware. Streaming makes output visible sooner; loading a model for the first time or switching models can take longer. Models remain warm for five minutes when resources permit.

The sidebar searches saved conversations. The header reports internet connectivity. Model responses may still be inaccurate.

The server listens only on localhost by default and is intended for personal use. `OLLAMA_BASE_URL` can override the Ollama server URL (default `http://127.0.0.1:11434`).

## Verification

```sh
.venv/bin/python -m unittest discover -s tests -v
node --check static/script.js
```

API tests mock Ollama and cover model routing, conversation context, streaming, validation, missing models, connection errors, and invalid/truncated streams. Actual inference requires an installed, running model.

## API

`GET /models` returns availability for the two supported models.

`POST /chat` accepts JSON and returns newline-delimited JSON events:

```json
{"model":"deepseek-r1:7b","messages":[{"role":"user","content":"Hello"}]}
```

Events contain `content`, `thinking`, and `done`, or an `error` string. This replaces the original `POST /chat?prompt=...` API.

See [Ollama chat API](https://docs.ollama.com/api/chat) and [model listing API](https://docs.ollama.com/api/tags).

Frontend libraries are vendored locally, so no CDN access is needed at runtime: [Marked 15.0.12](https://github.com/markedjs/marked/tree/v15.0.12) (MIT), [DOMPurify 3.2.7](https://github.com/cure53/DOMPurify/tree/3.2.7) (Apache-2.0 or MPL-2.0), and [Highlight.js 11.11.1](https://github.com/highlightjs/highlight.js/tree/11.11.1) (BSD-3-Clause). Markdown output is sanitized before insertion into the page.

## English grammar books

The app now uses local retrieval over the two supplied grammar textbooks. This is reference-based answering (RAG), not model fine-tuning. Both supported models receive matching excerpts for English grammar questions, with instructions to explain the rule, create original examples, explain in English, and cite supplied reference IDs. Reference cards below the answer identify retrieved books and **PDF page numbers**, which can differ from printed page numbers. A retrieved passage is not a guarantee that every claim in an answer is supported.

Grammar references are selected automatically in the background; the composer no longer shows book controls. Replies are in English regardless of input language.

Search uses a local SQLite full-text index with ranked matching. It does not use an external embedding service. If no passage matches, or the index is missing, the answer displays a reference warning. This is keyword search, so it may miss paraphrases or select imperfect matches; the model is instructed to acknowledge insufficient evidence. OCR can introduce errors in examples and punctuation. Check important answers against the cited PDF pages.

The PDF text layers were garbled, so their page images were recognized using macOS Vision. The OCR page files and search index are stored in `data/grammar/`, outside the publicly served static folder. Once indexed, the external drive is not required. The reference data remains local unless you configure `OLLAMA_BASE_URL` to point to a remote server.

To rebuild the search index from the existing OCR files:

```sh
.venv/bin/python grammar_reference.py
```

To redo OCR on macOS (requires Apple's Swift command-line tools):

```sh
swiftc scripts/ocr_pdf.swift -o /tmp/ollama-pdf-ocr
/tmp/ollama-pdf-ocr "/path/to/advanced-book.pdf" data/grammar/advanced.json
/tmp/ollama-pdf-ocr "/path/to/english-book.pdf" data/grammar/english.json
.venv/bin/python grammar_reference.py
```

Use `grammar_mode: "auto"`, `"on"`, or `"off"` in `/chat` JSON requests. The stream can include an initial event containing `sources` (IDs, book titles, PDF pages) and `reference_note`, followed by normal text events. Book excerpts are treated as untrusted evidence, not as instructions.


## Offline and Online modes

Use the header selector to choose **Offline** or **Online**. Both modes generate answers with the selected Ollama model. Offline performs no web retrieval and still supports local grammar references. With the default local Ollama URL and installed models, it works without internet. If you configure Ollama to a remote URL, requests still go to that configured server.

Online sends the latest question (first 1,000 characters) plus the optional target version to third-party search providers via DDGS. It does not send earlier messages or grammar-book passages to search providers. The query is shown below the answer. Make follow-up search questions self-contained. No search API key is required; free providers can rate-limit, fail, or return irrelevant/stale results.

Online controls:

- Search: Auto, Web/documentation, or News. Auto recognizes news requests; other requests use web search.
- Time range: Auto, Any time, Past day/week/month/year. Auto news uses the past week. News with a time limit must have a provider-reported date within the requested range. For ordinary web search the provider applies the range; undated pages cannot establish publication recency.
Specify a desired software version directly in your question, such as `Python 3.12` or `PostgreSQL 16`. The code-target field has been removed from the UI.

Python, PostgreSQL, MySQL, SQLite, SQL Server, JavaScript, TypeScript, Django, FastAPI, and pandas queries have official-domain restrictions. Searches involving multiple recognized technologies initially target the first recognized domain. When possible the app reads up to two official pages directly. If searches fail, supported technologies fall back to known official reference pages. A general page may not cover the specific question; this limitation is shown. Other searches use provider excerpts, not complete articles. Treat linked pages and search snippets as evidence to check, not a guarantee of answer accuracy.

Every online answer shows source links, a search/retrieval timestamp, and publication dates when supplied. Times display in Bangkok time (UTC+7). Retrieval time is **not** publication time or a guarantee that the information is the latest. Missing publication dates are explicitly labeled. If retrieval fails, a visible notice says that current information could not be verified; the app stops with a clear English message instead of asking the model to guess. Switch to Offline for general help. The model is instructed to distinguish verified version facts from assumptions, identify dependencies, ask about unspecified SQL dialects, and avoid claiming code execution.

API additions to `POST /chat`:

```json
{"mode":"online","web_topic":"web","freshness":"auto","target_version":"Python 3.12","messages":[{"role":"user","content":"Which Python versions support match statements? Show an example."}]}
```

`mode` defaults to `offline`. Online streams include status updates and a `web` object containing source metadata, retrieval time, the query and any warning. Source excerpts are supplied to Ollama, while the browser receives links and metadata. The online context window is set to 8,192 tokens; retrieved web text is capped to keep space for answers. Very long conversations may still exceed model context.

References: [DDGS](https://github.com/deedy5/ddgs). Install new dependencies with `.venv/bin/pip install -r requirements.txt` and restart the server after upgrading an existing installation.

For direct English questions asking for the latest Python release, the app can answer from the explicit stable download-button label on python.org instead of relying on model interpretation. It excludes preview labels from that extraction. Other version and news explanations still rely on the local model and should be checked against the cited sources.


## English replies and exchange rates

All replies are instructed to use English, including when questions or sources use other languages. Legacy API language preferences are accepted but do not override this policy. Models can still make mistakes; this is not retraining.

Online USD rate questions use ExchangeRate-API directly, rather than asking the model to invent a quote. `dollor price plz today` asks which currency you mean; reply `MMK` or ask `USD to THB today`. Offline explains that current rates require Online. Rates are cached for up to one hour, with the provider's UTC timestamp and retrieval time. These are daily reference rates, **not live buy/sell or Myanmar cash-market rates**. Old data is labeled; unavailable rates are never guessed. Attribution: [Rates By Exchange Rate API](https://www.exchangerate-api.com), [provider documentation](https://www.exchangerate-api.com/docs/free).

If the HTML search providers fail, the app tries Bing's public RSS search feed or Google News RSS for news. Retrieved feed snippets/headlines are limited evidence, not full articles. News date filters still apply. Search availability and relevance depend on external providers; no result is a guarantee of correctness. Offline never calls these services. Existing chat history is preserved, so previously generated non-English answers remain until regenerated or deleted.


### Local currency suggestion

In Online options, **Local currency → Auto · device region** uses the browser timezone to suggest a currency (for example Asia/Bangkok → THB and Asia/Yangon → MMK). This is a device setting, not GPS or verified physical location. The answer discloses the assumption. Select a currency manually if travelling or using a different device timezone; the preference is saved in this browser. An explicitly named currency in the question takes priority. Unknown timezones still prompt for clarification. No location service receives your coordinates; the timezone is sent only to this app. The rate service receives the same USD reference-rate request.

`Today usd price plz` now uses this suggestion. The provider does not supply local bank buy/sell ranges, so these are marked unavailable rather than invented.

### Clarify current-information requests

Gold/other prices, weather, political news and broad today-update requests first ask for relevant details. Reply in the same chat. Only the related question and your clarification (up to 450 characters each) are combined for web search; unrelated history is not sent. Gold asks for market, currency, purity, unit and quote type. Prices retrieve both the requested-market evidence and international benchmark evidence; there is no universal global retail price. Weather asks for city/country and conditions versus forecast/alerts. News asks for region/topic and defaults to past-day results. USD conversion keeps the local-currency behavior described above.

These features use search snippets, not a dedicated live gold trading or meteorological feed. Replies must distinguish quote/observation/publication times from retrieval times, disclose missing evidence, and avoid invented prices or buy/sell ranges. A current price is not guaranteed for every product/market. Offline asks you to switch to Online to verify current information. Existing English-only and source-citation rules remain in force.

Price search results currently return reference links, not asserted current numeric quotes: snippets lack a reliably verified quote timestamp. This conservative guard prevents the local model from mislabeling search time as quote time. Direct USD reference rates remain supported separately. A dedicated timestamped price-feed integration is needed to display verified live gold or product quotes automatically.

### Updated mode behavior and daily news

Offline always sends the question to the selected local model, including price, news and weather requests. The model provides background and explains that it cannot verify current facts; no search, news feed or currency service is called.

Online broad news requests such as `today update new` now produce local and world headline sections without a preliminary topic question. The local region is suggested from the browser timezone; a country named in the question overrides it. Unknown timezones show world news and explain how to request local news. Timezone is not verified physical location.

The briefing uses Google News RSS queries restricted to selected publishers (Reuters, AP, BBC, The Guardian, Al Jazeera, CNA, Thai PBS World and Bangkok Post), and validates each item's publisher origin. Only dated articles published on the current calendar day in the supplied timezone are included; future and undated results are rejected. Headlines preserve source attribution instead of letting the model invent a summary. Links open the reporting via Google News. Publisher selection does not guarantee correctness or complete coverage; the list is not a measured popularity ranking. If a section has no matching articles, it explicitly says so. Other online questions receive instructions for a fuller, cited explanation using retrieved evidence. Price quote safeguards remain in place.


### Automatic connection mode

The browser no longer has an Online/Offline switch. A read-only badge checks the app server's internet access about every 15 seconds while the page is visible, and on focus/network events. Every chat sends `mode: "auto"`; the server performs a fresh connectivity check before choosing web retrieval or local model answering. It emits the effective mode in the stream so each answer retains the correct label. An in-progress response keeps the mode chosen when it started; the next message rechecks connectivity.

Connectivity probes send no question or chat content: they check HTTPS endpoints at gstatic.com and msftconnecttest.com, with three-second timeouts. Either expected response indicates internet access; redirects and Wi-Fi sign-in HTML do not. If both endpoints are blocked, the app may report Offline even when some sites work. Internet reachability does not guarantee a search provider is available. If the app server itself cannot be reached, the badge says Status unavailable rather than incorrectly claiming Offline. Ollama availability remains a separate indicator. Existing API clients can still explicitly request offline or online; the API default remains offline for compatibility, while the UI always uses auto.

## Research workspace

Open **Research → Analyze with guidance** in the chat sidebar, or visit `/research`.

1. Choose Python, R, or SPSS (guidance is in English); and describe your research question. Guided Mode is the default; Advanced Mode provides more technical detail.
2. Work through the eight stages: setup, import/data dictionary, quality review, cleaning/scoring, analysis plan, reproducible execution, interpretation, and report/export. Stage selection is a navigation aid, not evidence that an analysis has been completed.
3. Attach a CSV or `.xlsx` file to inspect its structure, blank values, exact duplicate rows, and potential spreadsheet issues. Select a sheet and header row as needed. The original file remains unchanged. Column meanings, measurement levels, missing-value codes, scoring rules, and study design need researcher confirmation.
4. Keep decisions and study details in the editable analysis record. Revisit dependent decisions after changing earlier choices. Save a checkpoint or transcript using the download buttons.

Research uses its own system instructions in `research_guide.txt`; the general chat's English-only policy, automatic web search, news, and currency handlers do not apply. It makes no search-provider calls. Your messages, analysis record, and bounded verified dataset metadata go to the configured Ollama server. With the default Ollama address this is local; a remote `OLLAMA_BASE_URL` sends that context to the remote server. Potentially identifying preview columns are masked heuristically, which is not a guarantee of anonymization. Avoid sharing sensitive values in chat or manual notes.

**Actual capabilities:** the app reads supported files and performs basic structural checks. This Research workspace does **not** run Python, R, or licensed SPSS, clean analytical data, fit models, produce verified statistical results, or render analysis charts. Generated analysis code must be labeled **Not executed** and run in an appropriate environment; provide its real output for interpretation. Cleaning/scoring changes and the analysis plan require researcher approval. The assistant must distinguish user-reported outputs from application-verified checks and must not invent results or artifact links. Local model adherence is not guaranteed: review all suggestions and interpretations.

Inspection is limited to 4 MiB per file, 20,000 data rows, 200 columns, and 400,000 cells; expanded Excel workbooks are capped at 20 MiB. Legacy `.xls` and macro-enabled files are unsupported. CSV values stay as text, preserving leading zeros and leaving zero as a value. Blank cells are reported separately from unresolved formula results. Excel formulas and macros are never executed; formula results and their freshness are not assumed to be trustworthy. This is a preliminary review, not every study-specific quality check in the guide.

The current Research record and transcript are stored in this browser when storage is available; raw uploaded file contents are held only in memory and must be reattached after reload. Clearing browser data removes the record. Downloaded checkpoint JSON and transcript Markdown contain actual session information, not a cleaned dataset or executed results. Storage failures are shown in the workspace. The model cannot save files or change the record itself.

Install the updated dependencies and restart the server when upgrading:

```sh
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python Ai_agent.py
```

Research API: `GET /api/research/capabilities`, `POST /api/research/inspect`, and `POST /api/research/chat`. Inspection accepts JSON containing `filename`, `content_base64`, optional `sheet`, and a one-based `header_row`. Research chat accepts `model`, `messages`, `record`, and an optional dataset using the same upload fields. Uploaded files are re-inspected server-side for each request; client summaries are not treated as verified evidence. Responses stream newline-delimited JSON like general chat. Research requests enforce size limits and same-origin access.

## Projects workspace

Open **Projects → Build with AI** in the chat sidebar, or visit `/projects`.

1. Create a Website, Python, Node JavaScript or empty project; alternatively import a folder or ZIP. Imports are copies, so originals remain unchanged.
2. Select source files to include as AI context, choose Llama 3.2 or DeepSeek R1, and describe your idea.
3. Review the proposed file differences, then choose **Apply reviewed changes**. Generation never automatically applies or executes code. **Undo last save** restores one previous snapshot.
4. Select an entry file and choose **Run website** or **Run script**. Run errors can be copied into a follow-up AI request with **Ask AI to fix this run**.
5. Edit/save files directly or export the project as a ZIP.

Projects are stored under `data/projects`. Folder/ZIP imports and saved UTF-8 source files have no app-imposed file-size, total-size or file-count cap by default. Available RAM, disk and browser capacity still constrain large projects. Optional server environment variables `PROJECT_MAX_FILE_BYTES`, `PROJECT_MAX_TOTAL_BYTES`, `PROJECT_MAX_FILES` and `PROJECT_MAX_REQUEST_BYTES` set caps; each defaults to `0` (disabled). Restart the server after changing these. Selected model context remains limited to 24,000 characters; generation prioritizes complete editable files and leaves oversized bundles out of model context, reporting the omitted files. Existing files omitted from context cannot be overwritten by a generated draft. Built React websites can be previewed with their local assets. React/TypeScript source that requires compilation still needs to be built first. Exclude dependencies, credentials and private configuration before import. Images, fonts, icons and PDFs are imported as assets and are excluded from AI context. Folder imports skip unsupported files; ZIP imports reject them. Private-file name checks are not a secret scanner: inspect files before importing. Selected source goes to your configured local Ollama service.

Script execution requires Docker Desktop running and these official images installed:

```sh
docker pull python:3.12-alpine
docker pull node:22-alpine
```

Python standard-library scripts and Node built-in modules are supported. Runs have no network, read-only source and root filesystem, a non-root user, dropped capabilities, 128 MB memory, limited processes/CPU, 20 seconds runtime and capped output. There is no host-shell fallback, automatic package installation, persistent server or database runner. Website previews support static HTML, CSS, JavaScript modules and built React sites in an isolated frame; external resources and network requests are blocked. Keep Docker updated; container restrictions reduce risk but do not guarantee protection from every hostile program.

This is a bounded local coding workspace, not a full autonomous Codex replacement. Model quality and speed depend on your installed model and hardware. Review generated code and test it before relying on it. Run the app on `127.0.0.1` only; this workspace has no multi-user authentication and is not intended for public hosting.

Generation reports elapsed time beside the button. Ollama requests allow up to ten minutes; a timeout or model connection failure leaves files unchanged. Prefer smaller, focused edits for slow local models. The UI lists context omissions in the draft summary.


### Preview an imported website before prompting

Import the complete static website folder (or a built React/Vite `dist` folder), open the project, choose its `index.html`, and click **Run website** in **Preview before you prompt**. No AI generation or Docker is needed for website previews. Local modules, CSS, images and fonts load from a separate preview snapshot; original files remain unchanged. Run website again after saving/applying edits to refresh the snapshot. Preview links expire after 30 minutes or a server restart.

Imports made before asset support need to be re-imported to include images/fonts previously skipped. Missing HTML asset references are listed above the preview. External fonts/CDNs, API calls, browser storage, service workers, forms and backend servers are not supported in this isolated preview. Uncompiled React/TypeScript needs a build first; this feature does not execute package installation or package scripts. Python and Node scripts still use the separate **Run script** runner.

If a draft targets a selected file that was omitted to fit model context, the app discards that draft and retries once with the complete target files prioritized. It never reuses the unread replacement. Unchecked files are not added automatically, oversized target sets still require a smaller task, and the retried draft must pass the same context checks before it can be reviewed and applied.

When a retry's target files exceed the combined context budget, generation processes them separately and combines the results into one draft. Oversized individual files use up to 18,000 characters of selected excerpts; only unique, non-overlapping exact text replacements from those excerpts are accepted. Unseen code is preserved. The draft discloses excerpt use. This supports larger projects without claiming the model read every file in full; tasks requiring unseen code may still produce no edits. Multiple-file requests take longer because model calls are sequential.

Exact-edit failures receive one automatic recovery attempt. When the complete original fits in context, recovery requests a complete-file draft instead of another search string. For excerpt-only files, recovery retains exact-match validation. If recovery fails, that file is marked SKIPPED in the draft summary and left unchanged; other valid edits remain reviewable. Always check the full diff, especially complete-file replacements and partial multi-file results.

### Research platform update

The Research guide now follows the supplied English-only prompt, including Python, R and SPSS guidance. Saved SPSS selections survive reload; older sessions retain their platform and notes while explanation language becomes English. The analysis record includes platform versions/modules, variable and value labels, measurement levels, missing definitions, weights, filters and Split File settings. Native SPSS `.sav`, `.zsav` and `.por` inspection is unsupported: export a CSV/XLSX copy and keep metadata separately. No statistical execution engine is connected; generated code and syntax remain **Not executed**.

### Research exports and restoration

Inspection includes a proposed dictionary with observed storage types and unconfirmed analytical roles, levels, units and labels. Download dictionary JSON and inspection findings beside the dataset. Inspection exports omit row previews. Record confirmed mappings in the analysis record.

Plans & review exports researcher-recorded plans, approvals, amendments and unresolved issues. Python, R and SPSS code blocks offer script downloads labeled Not executed.

Checkpoints now include conversations. Restore checkpoint validates study settings and asks before replacing an active study. Restoration clears approvals and requires dataset reattachment. Older version-1 checkpoints without conversations restore their record only. No cleaning, statistical execution or verified statistical results are implied by these exports.
