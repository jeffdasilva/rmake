export LEX := global
define DECL
owned: CAP := $(eval private LEX ?= $$(file >>rhs,unexpected))$(shell /usr/bin/printenv LEX)
endef
$(foreach LEX,local,$(eval $(value DECL))$(info outer=[$(LEX)]/[$(shell /usr/bin/printenv LEX)])$(foreach INNER,one,$(info nested=[$(LEX)]/[$(shell /usr/bin/printenv LEX)])))
.PHONY: owned
owned: ; @$(info cap=[$(CAP)] outside=[$(LEX)]/[$(shell /usr/bin/printenv LEX)]):
