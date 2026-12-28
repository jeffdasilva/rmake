setup := $(shell touch -d @1600000000 input)
result:: input
	@attempt=0; until test -f ready; do attempt=$$((attempt + 1)); test $$attempt -lt 200 || exit 8; sleep 0.01; done; echo built >result
result:: input
	@attempt=0; until test -f ready; do attempt=$$((attempt + 1)); test $$attempt -lt 200 || exit 8; sleep 0.01; done; false
.PHONY: release
release:
	@$(file >ready)
