.PHONY: install test-core quickstart install-health install-heartbeat install-telegram install-monitor install-observe install-ollama install-privileged dashboard run dev check test test-integration cov lint clean

# First-time setup: install Python deps + build the dashboard.
# Installs every pack plus the voice pack's `runtime` extra (pipecat/torch):
# this is the laptop dev workflow (`make run`/`make dev` run the voice pipeline
# via main.py). Headless deploys (Docker/VPS) intentionally skip it; see
# doc/portability.md.
install:
	uv sync --all-packages --extra runtime
	cd dashboard && npm install && npm run build

# The 2-minute on-ramp: uv sync (no dashboard, no voice runtime), ensure .env,
# detect a model backend (API key or Ollama), and print the next commands.
# This is the LIGHT path — `bash scripts/install.sh` is the always-on one.
quickstart:
	bash scripts/quickstart.sh

# Copy systemd USER units, templating the checkout path the way scripts/install.sh
# does: the checked-in units say %h/Code/lhassa; this clone may live anywhere.
# Usage: $(call install_units,unit1 unit2 ...)
define install_units
	mkdir -p $(HOME)/.config/systemd/user
	for u in $(1); do sed "s|%h/Code/lhassa|$(CURDIR)|g" scripts/systemd/$$u > $(HOME)/.config/systemd/user/$$u; done
endef

# Install + enable the LLM-free PC-state health timer (user unit, no sudo)
install-health:
	$(call install_units,lhassa-health.service lhassa-health.timer)
	systemctl --user daemon-reload
	systemctl --user enable --now lhassa-health.timer
	@echo "Health checks scheduled. Status: systemctl --user status lhassa-health.timer"

# Install + enable the brain heartbeat timer (user unit, no sudo). Each beat
# advances the brain one step() tick — deterministic, zero tokens.
install-heartbeat:
	$(call install_units,lhassa-heartbeat.service lhassa-heartbeat.timer)
	systemctl --user daemon-reload
	systemctl --user enable --now lhassa-heartbeat.timer
	@echo "Heartbeat scheduled. Status: systemctl --user status lhassa-heartbeat.timer"

# Install + enable the Telegram inbound poller (user unit, no sudo). The poller is
# the lhassa-telegram pack (`python -m lhassa.telegram.poller`; `make install`
# syncs every pack). Re-run this after upgrading from a unit that still runs the
# deprecated `python -m lhassa.notify.telegram_inbound` alias. Credential-gated:
# set LHASSA_TELEGRAM_BOT_TOKEN + LHASSA_TELEGRAM_CHAT_ID in .env first, or it
# logs once and exits without touching the network.
install-telegram:
	$(call install_units,lhassa-telegram.service)
	systemctl --user daemon-reload
	systemctl --user enable --now lhassa-telegram.service
	@echo "Telegram poller enabled. Status: systemctl --user status lhassa-telegram.service"

# Install + enable the always-on $0 monitor watcher (user unit, no sudo). The unit
# ships LHASSA_MONITOR_ENABLED=1; idle ticks cost zero tokens.
install-monitor:
	$(call install_units,lhassa-monitor.service)
	systemctl --user daemon-reload
	systemctl --user enable --now lhassa-monitor.service
	@echo "Monitor watcher enabled. Status: systemctl --user status lhassa-monitor.service"

# Install + enable the read-only observers (user unit, no sudo). Opt-in: with no
# `enabled` list in ~/.lhassa/observe.json it observes nothing and exits (see
# doc/observe.md). The sway observer needs SWAYSOCK in the user manager.
install-observe:
	$(call install_units,lhassa-observe.service)
	systemctl --user daemon-reload
	systemctl --user enable --now lhassa-observe.service
	@echo "Observers enabled. Status: lhassa observe status"

# Install + enable the local Ollama server (user unit, no sudo).
install-ollama:
	$(call install_units,ollama.service)
	systemctl --user daemon-reload
	systemctl --user enable --now ollama.service
	@echo "Ollama server enabled. Pull the embedding model with: ollama pull nomic-embed-text"
	@echo "Then re-embed stored memory with: uv run lhassa memory reindex"

# Install the scoped NOPASSWD sudoers drop-in so lhassa can run admin commands as
# root (allowlist only). Needs sudo; you'll be prompted for your password.
install-privileged:
	sudo bash scripts/install-privileged.sh

# Rebuild the React dashboard (run after editing dashboard/src/)
dashboard:
	cd dashboard && npm run build

# Start Lhassa (voice + API server + scheduler)
run:
	uv run python main.py

# Start with debug mode on (shows live STT transcriptions)
dev:
	LHASSA_DEBUG=1 LHASSA_LOG_LEVEL=DEBUG uv run python main.py

# Dashboard hot-reload dev server (proxies API to :7766)
dashboard-dev:
	cd dashboard && npm run dev

# Validate environment before running (no API calls)
check:
	uv run python scripts/check.py

# Run the test suite: core + every pack, dev extra. The voice pack's `runtime`
# extra (pipecat/torch) is not needed: its tests run without audio, and the
# pipecat-comparison tests skip when it is absent (they run after `make install`).
test:
	uv run --all-packages --extra dev python -m pytest

# Real end-to-end integration tests (tests/test_integration_heartbeat.py):
# a live CLI subprocess (opencode/claude/codex, whichever is on PATH) and a
# real on-disk DB file, no provider/DB mocks. Excluded from `make test` by
# default (see pyproject.toml's addopts); run explicitly, and expect it to
# take longer and spend a little real token budget.
# Core alone, no packs installed: proves core never needs a pack. Uses its own
# environment so the everyday .venv keeps every pack.
test-core:
	UV_PROJECT_ENVIRONMENT=.venv-core uv sync --extra dev
	UV_PROJECT_ENVIRONMENT=.venv-core uv run --no-sync python -m pytest tests -q

test-integration:
	uv run --all-packages --extra dev python -m pytest -m integration -q

# Coverage baseline over the unit suite (respects pyproject's `-m "not
# integration"` addopts — same tests `make test` runs, just measured). A
# separate target on purpose: coverage instrumentation slows the run, so it
# never rides along with the fast default `make test`. HTML report in
# htmlcov/index.html.
cov:
	uv run --extra dev python -m pytest tests/ -q --cov=lhassa --cov-report=term-missing:skip-covered --cov-report=html

# Lint with ruff
lint:
	uv run --all-packages --extra dev python -m ruff check .

clean:
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	rm -rf dashboard/dist
