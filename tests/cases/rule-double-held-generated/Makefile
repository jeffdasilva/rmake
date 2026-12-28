setup := $(shell printf 'object\n' >input && touch -d @1600000000 input && touch -d @1600000010 client)
result:: input
	@echo $$$$ >running; attempt=0; until test -f gatef; do attempt=$$((attempt + 1)); test $$attempt -lt 200 || exit 8; sleep 0.01; done; echo yes >>log
result:: generated
	@echo done >second
generated:
	@echo done >generated
client: result
	@printf '%s\n' '$@|$^|$?' >linked
.PHONY: release
release:
	@$(file >ready)
task:
	@attempt=0; until test -f ready; do attempt=$$((attempt + 1)); test $$attempt -lt 200 || exit 8; sleep 0.01; done; echo task >task
gate: task
	@$(shell sh wait-head.sh)test "$(.SHELLSTATUS)" = 0
