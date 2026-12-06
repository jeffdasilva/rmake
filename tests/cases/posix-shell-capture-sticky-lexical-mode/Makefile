ERREXIT = $(if $(findstring e,$(shell printf '%s' "$$-")),on,off)
$(info before flags=[$(.SHELLFLAGS)]/$(origin .SHELLFLAGS) shell=[$(ERREXIT)])
$(let FRAME,one,$(eval .POSIX:)$(info lexical flags=[$(.SHELLFLAGS)]/$(origin .SHELLFLAGS) shell=[$(ERREXIT)]))
$(info after flags=[$(.SHELLFLAGS)]/$(origin .SHELLFLAGS) shell=[$(ERREXIT)])

.PHONY: all control
all: control
all: ; @$(info goal flags=[$(.SHELLFLAGS)]/$(origin .SHELLFLAGS) shell=[$(ERREXIT)]):
control: .SHELLFLAGS := -c
control: ; @$(info control flags=[$(.SHELLFLAGS)]/$(origin .SHELLFLAGS) shell=[$(ERREXIT)]):
