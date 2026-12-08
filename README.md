# AI Support Bot

A customer support assistant that answers questions from a company's own
documentation, on WhatsApp, Facebook Messenger and a website chat widget. You
write what the business knows in a few markdown files; the bot finds the
relevant sections for each question and asks Claude to answer using only that
text. When the answer isn't in the files, it says so and hands the customer
over to a human instead of making something up. It is a small FastAPI app with
no database and no vector store, so one person can read all of it in an
afternoon and run it on a cheap VPS.

The knowledge in `knowledge/` is for **Harbor Lane Travel, a made-up travel
agency** used as demo content. Replace it with your own.

## How it works

```mermaid
flowchart LR
    WA[WhatsApp user] -->|Meta webhook| WH1[POST /webhooks/whatsapp]
    FB[Messenger user] -->|Meta webhook| WH2[POST /webhooks/messenger]
    WEB[Website visitor] -->|widget.js| CHAT[POST /chat]

    WH1 --> SIG{Signature valid?}
    WH2 --> SIG
    SIG -->|no| REJECT[403]
    SIG -->|yes| ASSIST

    CHAT --> ASSIST[SupportAssistant]
    ASSIST --> KB[(knowledge/*.md<br/>BM25 search)]
    ASSIST --> MEM[(Per-user memory<br/>last turns, TTL)]
    ASSIST --> CLAUDE[Claude API]

    ASSIST -->|reply| GRAPH[Graph API send]
    GRAPH --> WA
    GRAPH --> FB
    ASSIST -->|JSON reply| WEB
```

1. A message arrives on one of the three channels.
2. Meta webhooks are checked against the `X-Hub-Signature-256` header, so
   nobody can post fake messages to the bot.
3. The knowledge files are split into one chunk per heading. The question
   is scored against every chunk with BM25 (classic keyword ranking), and the
   best few chunks are attached to the question.
4. Claude gets those chunks, the last few messages of the conversation, and
   a system prompt that says: answer only from this text, otherwise reply with
   the hand-off sentence.
5. The answer is sent back on the same channel.

## Features

- **Three channels, one brain:** WhatsApp Cloud API, Facebook Messenger and
  web chat all share the same assistant.
- **Grounded answers:** Claude only answers from your files and hands off to
  a human when it doesn't know. The web endpoint returns `"handoff": true` so
  you can alert your team.
- **No vector database:** plain-Python BM25 search over markdown. Edit a file
  and restart; there is no training or indexing step.
- **Webhook security:** HMAC-SHA256 signature check on every Meta delivery,
  compared in constant time. Without an app secret configured, webhooks are
  refused rather than trusted.
- **Short memory:** each user's last few exchanges, kept in RAM and forgotten
  after 30 minutes of silence.
- **Duplicate protection:** Meta sometimes delivers the same message twice;
  each message id is answered once.
- **Embeddable widget:** one `<script>` tag, no framework, renders replies with
  `textContent` so they can't inject HTML.
- **Tested without network:** the test suite fakes Claude and the Graph API,
  so it runs offline with no API key.

## Quick start

Requires Python 3.11 or newer.

```bash
git clone https://github.com/BawanXg/ai-support-bot.git
cd ai-support-bot
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

cp .env.example .env             # then add your ANTHROPIC_API_KEY
uvicorn app.main:create_app --factory --reload
```

Open http://127.0.0.1:8000 and click the chat bubble.

Run the tests:

```bash
python -m pytest
```

### Using your own content

Put your own `.md` files in `knowledge/` and set `BUSINESS_NAME` in `.env`.
Use `#` for the page title and `##` for each topic. Every `##` section
becomes one searchable chunk, so keep each one about a single topic and write
it so it makes sense on its own.

### Choosing the model

The default is `claude-opus-5-5` with `CLAUDE_EFFORT=low`, which suits short
chat answers. Requests use the API's server-side fallback (`fallbacks:
"default"`): if the main model declines a request, the API retries it on a
fallback model inside the same call. If a reply is still refused, the customer
gets the hand-off message.

## Connecting WhatsApp

1. Create an app at [developers.facebook.com](https://developers.facebook.com)
   and add the **WhatsApp** product.
2. From **WhatsApp > API Setup**, copy the **Phone number ID** into
   `WHATSAPP_PHONE_NUMBER_ID` and an access token into `WHATSAPP_TOKEN`. The
   temporary token expires after 24 hours; for production create a
   **System User** token in Business Settings.
3. From **App settings > Basic**, copy the **App secret** into
   `META_APP_SECRET`.
4. Pick any long random string for `META_VERIFY_TOKEN`.
5. In **WhatsApp > Configuration**, set the callback URL to
   `https://your-domain/webhooks/whatsapp`, enter the same verify token, and
   subscribe to the `messages` field.

Meta only calls HTTPS URLs, so the bot has to be deployed (below) or exposed
with a tunnel such as ngrok while you test.

## Connecting Messenger

1. In the same Meta app, add the **Messenger** product and connect your
   Facebook Page.
2. Generate a **Page access token** and put it in `MESSENGER_PAGE_TOKEN`.
   The app needs the `pages_messaging` permission.
3. Set the callback URL to `https://your-domain/webhooks/messenger` with the
   same verify token, and subscribe the page to `messages`.

`META_APP_SECRET` is the same for both channels because it belongs to the app.

## Adding the widget to a website

```html
<script src="https://your-domain/static/widget.js"
        data-api="https://your-domain"
        data-title="Your Business"
        defer></script>
```

If the website is on a different domain than the bot, add it to
`ALLOWED_ORIGINS` in `.env` (for example `https://www.your-business.com`).

## Deploying on a Linux VPS (systemd + nginx)

These steps assume Ubuntu/Debian and a domain pointing at the server.

```bash
# 1. Code and dependencies
sudo adduser --system --group supportbot
sudo git clone https://github.com/BawanXg/ai-support-bot.git /opt/ai-support-bot
cd /opt/ai-support-bot
sudo python3 -m venv .venv
sudo .venv/bin/pip install -r requirements.txt

# 2. Secrets, readable only by the service user
sudo cp .env.example .env
sudo nano .env
sudo chown supportbot:supportbot .env && sudo chmod 600 .env

# 3. Run it as a service
sudo cp deploy/ai-support-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now ai-support-bot
sudo journalctl -u ai-support-bot -f        # watch the logs

# 4. nginx in front, with HTTPS
sudo cp deploy/nginx.conf /etc/nginx/sites-available/ai-support-bot
sudo nano /etc/nginx/sites-available/ai-support-bot     # set your domain
sudo ln -s /etc/nginx/sites-available/ai-support-bot /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d bot.example.com
```

The app listens on `127.0.0.1:8000` only; nginx is the single public entry
point and adds a per-IP rate limit on `/chat`. Run **one** worker: conversation
memory lives inside the process.

To update: `git pull`, then `sudo systemctl restart ai-support-bot`.

## Project structure

```
ai-support-bot/
├── app/
│   ├── main.py          # FastAPI app and all HTTP endpoints
│   ├── assistant.py     # retrieval + prompt + Claude call + hand-off
│   ├── knowledge.py     # markdown chunking and BM25 search
│   ├── memory.py        # per-user conversation memory with TTL
│   ├── meta.py          # Meta signature check, payload parsing, Graph API sends
│   └── config.py        # settings from environment variables
├── knowledge/           # the business's own docs (demo: Harbor Lane Travel)
├── static/
│   ├── index.html       # demo page
│   └── widget.js        # embeddable chat widget
├── tests/               # pytest suite, runs offline
├── deploy/              # systemd unit and nginx site
├── .env.example
└── requirements.txt
```

## Limits and next steps

This is a deliberately small template. For a busy production deployment you
would probably add:

- a database for conversation history, so it survives restarts and more than
  one worker can run;
- a notification (email, Slack, a dashboard) when `handoff` is true;
- a queue for webhook processing instead of FastAPI background tasks;
- embeddings-based search if the knowledge grows beyond a few hundred sections.

## License

MIT. See [LICENSE](LICENSE).

---

Built by Bawan Goran ([@BawanXg](https://github.com/BawanXg)).
