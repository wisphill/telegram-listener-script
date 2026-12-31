PYTHON ?= python3
SCRIPT = telegram_listener.py

.PHONY: run build install uninstall
run:
	$(PYTHON) $(SCRIPT)

build:
	@$(PYTHON) -c 'import ast, pathlib; [ast.parse(p.read_text(encoding="utf-8"), filename=str(p)) for p in (pathlib.Path("telegram_listener.py"), pathlib.Path("macos/telegram_listener.py"), pathlib.Path("macos/manage.py"))]; print("Python sources validated (macOS Intel and Apple silicon)")'

install: build
	@$(PYTHON) macos/manage.py install

uninstall:
	$(PYTHON) macos/manage.py uninstall
