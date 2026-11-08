PYTHON ?= python3
SCRIPT = telegram_listener.py

.PHONY: run
run:
	$(PYTHON) $(SCRIPT)
