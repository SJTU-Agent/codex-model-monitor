PYTHON ?= python3
RUN = $(PYTHON) -I -S -B
.PHONY: help demo test test-ui build install start status enable disable stop archive
help:
	@echo 'Offline: make demo | test | test-ui | build'
	@echo 'macOS:   make install | start | status | enable | disable | stop | archive'
demo:
	$(RUN) tools/demo.py
test:
	$(RUN) tests/test_routes.py
	$(RUN) tests/test_diagnostics.py
	$(RUN) tests/test_passive.py
	$(RUN) auto/test_session.py
	$(RUN) tests/test_package.py
	$(RUN) tests/test_compat.py
test-ui: demo
	node tests/test_demo.cjs
	node --check runtime/inside/ui.js
	node --check runtime/inside/checks.js
	node auto/check_ui.cjs --source
	node tests/ui.cjs
	$(RUN) hotkey/test_all.py
build:
	$(RUN) tools/manage.py build
install start status enable disable stop archive:
	$(RUN) tools/manage.py $@

.PHONY: package
package:
	$(RUN) tools/package.py
