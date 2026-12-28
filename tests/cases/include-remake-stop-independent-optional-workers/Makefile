.DEFAULT_GOAL := all
.PHONY: all
-include generated.mk neighbor.mk
.SECONDARY: middle after tail
generated.mk: broken .WAIT middle .WAIT after ; @echo unexpected
neighbor.mk: other-broken .WAIT tail ; @echo unexpected
broken other-broken: ; @false
middle: ; @$(file >middle-effect,done):
after: ; @$(file >after-effect,unexpected):
tail: ; @$(file >tail-effect,done):
all: ; @echo goal
