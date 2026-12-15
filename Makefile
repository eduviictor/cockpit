.PHONY: install lint fast test check verify dev service unservice deploy

install:
	uv --directory api sync
	@if [ -d web ]; then npm --prefix web ci && npm --prefix web exec playwright install chromium; fi
	@if [ "$$(git rev-parse --git-dir)" = "$$(git rev-parse --git-common-dir)" ]; then \
		uv run --project api pre-commit install; \
	elif [ -f "$$(git rev-parse --git-common-dir)/hooks/pre-commit" ]; then \
		echo "worktree: the pre-commit hook is shared with the main checkout, not reinstalled"; \
	else \
		echo "worktree: no pre-commit hook yet, run make install in the main checkout" >&2; \
		exit 1; \
	fi

lint:
	cd api && uv run ruff check --fix
	cd api && uv run ruff format
	@if [ -d web ]; then npm --prefix web run lint:fix && npm --prefix web run format; fi

fast:
	cd api && uv run ruff check
	cd api && uv run ruff format --check
	cd api && uv run mypy
	cd api && uv run lint-imports
	@if [ -d web ]; then npm --prefix web run check; fi

test:
	cd api && uv run pytest -q
	@if [ -d web ]; then npm --prefix web run test:e2e; fi

check: fast test

verify: fast
	cd api && uv run pytest -q --cov --cov-report=term
	cd api && uv run bandit -q -c pyproject.toml -r src scripts
	cd api && uv run pip-audit
	cd api && uv run vulture
	cd api && uv run xenon src scripts --max-absolute B --max-modules A --max-average A

dev:
	@trap 'kill 0' EXIT; (cd api && uv run python -m cockpit.server.main) & npm --prefix web run dev

ifeq ($(shell uname -s),Darwin)
AGENTS := $(HOME)/Library/LaunchAgents
DOMAIN = gui/$$(id -u)

# macOS: the same services as launchd agents of this user (no admin), started at login.
service:
	$(MAKE) deploy
	-launchctl bootout $(DOMAIN)/com.eduviictor.cockpit-watchdog 2>/dev/null
	launchctl bootstrap $(DOMAIN) $(AGENTS)/com.eduviictor.cockpit-watchdog.plist
	tailscale serve --bg --https=10000 http://127.0.0.1:3000
	@tailscale status --json | python3 -c 'import json,sys; print("No celular: https://" + json.load(sys.stdin)["Self"]["DNSName"].rstrip(".") + ":10000")'

# Its own session: a deploy started from a cockpit session must outlive the host it restarts.
deploy:
	COCKPIT_REPO=$(CURDIR) COCKPIT_REF=$(COCKPIT_REF) \
		python3 -c 'import os, sys; os.setsid(); os.execv(sys.argv[1], sys.argv[1:])' $(CURDIR)/scripts/deploy.sh

unservice:
	-tailscale serve --https=10000 off
	-for name in watchdog api web host; do launchctl bootout $(DOMAIN)/com.eduviictor.cockpit-$$name; done
	rm -f $(AGENTS)/com.eduviictor.cockpit-api.plist $(AGENTS)/com.eduviictor.cockpit-web.plist $(AGENTS)/com.eduviictor.cockpit-host.plist $(AGENTS)/com.eduviictor.cockpit-watchdog.plist
else
UNITS := $(HOME)/.config/systemd/user
LIVE := $(or $(XDG_DATA_HOME),$(HOME)/.local/share)/cockpit

# Runs api + web as user services that start with the PC, from a deployed copy of main,
# and publishes the web on the tailnet.
service:
	$(MAKE) deploy
	systemctl --user enable cockpit-api cockpit-web
	systemctl --user enable --now cockpit-watchdog.timer
	loginctl enable-linger $$USER
	tailscale serve --bg --https=10000 http://127.0.0.1:3000
	@tailscale status --json | python3 -c 'import json,sys; print("No celular: https://" + json.load(sys.stdin)["Self"]["DNSName"].rstrip(".") + ":10000")'

# Builds origin/main apart and switches only if it answers. Runs outside this shell:
# restarting the API would otherwise kill a session that runs inside the cockpit.
deploy:
	systemd-run --user --collect --wait --quiet --unit=cockpit-deploy-$$(date +%s) \
		--setenv=PATH --setenv=COCKPIT_REPO=$(CURDIR) --setenv=COCKPIT_REF=$(COCKPIT_REF) $(CURDIR)/scripts/deploy.sh

unservice:
	-tailscale serve --https=10000 off
	-systemctl --user disable --now cockpit-watchdog.timer cockpit-api cockpit-web cockpit-host
	rm -f $(UNITS)/cockpit-api.service $(UNITS)/cockpit-web.service $(UNITS)/cockpit-host.service $(UNITS)/cockpit-watchdog.service $(UNITS)/cockpit-watchdog.timer
	systemctl --user daemon-reload
endif
