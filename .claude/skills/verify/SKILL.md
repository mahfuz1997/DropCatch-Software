---
name: verify
description: "Check a change to DropCatch by running the built app and trying to break it. Use before shipping any change to what the app does, but not for docs or tests alone."
user-invocable: true
---

Run everything from the root of the repository. Never buy anything: use only the `dryrun` registrar, a new test database, and no real account keys.

1. Build: `(cd frontend && npm run build)`. The built console in `dropcatch/web/static` belongs in the commit.
2. Start the app on a test database in a temporary folder, without background services, so that it asks no outside site for anything:

   ```bash
   T=$(mktemp -d); python -c "import sys, uvicorn; from dropcatch.web.app import create_app; uvicorn.run(create_app(sys.argv[1], start_services=False), port=3990, log_level='warning')" "$T/test.db"
   ```

   Run it in the background and wait until http://127.0.0.1:3990 answers (up to half a minute the first time). When the change is in a background service, call that service directly, or test it against a local stand-in server.
3. Look for edge cases and try to break the change, in the browser (Playwright) and through the API: odd or huge input, a pasted list full of noise, Escape halfway, the same thing twice, a reload in the middle, an empty database, a restart with the same database, the setting switched off, a narrow window. The number on a tile must equal the names shown after tapping it.
4. When the change could slow a race or a page, measure it before and after.
5. When the change can be seen, look at it in every theme: `(cd frontend && npm run looks -- --page /sales)`, with the pages you changed. It starts an app of its own with made-up names and says what is cut off, overlaps or can't be read. Give a new page something to show in `tools/looks/demo.py`.
6. Run the tests: `python -m pytest -q`. They must not touch the network.
7. Stop the app you started. Say what you ran and what it showed. If it didn't build or start, give the error. Say what you didn't check.
