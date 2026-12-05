define adjust
MAKEOVERRIDES := Y=from-frame
MAKEFLAGS += --no-print-directory
endef
all:
	@$(foreach UNUSED,once,$(eval $(value adjust))$(info make payload=[$(filter Y=%,$(MAKEFLAGS))] shell payload=[$(filter Y=%,$(shell printf '%s' "$$MAKEFLAGS"))])):
