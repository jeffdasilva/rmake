define BEFORE
ordinary   \
  reader
endef
$(info ordinary=[$(value BEFORE)])
define $(info header)$(eval .POSIX:)BODY
first   \
  second
endef
AFTER := left   \
  right
$(info body=[$(value BODY)] after=[$(AFTER)])
all: ; @:
