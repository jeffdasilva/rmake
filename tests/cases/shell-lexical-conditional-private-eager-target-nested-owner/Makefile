export LEX := global
define DECL
owned: CAP := $(eval private unexport LEX ?= $$(file >>rhs,unexpected))$(shell /usr/bin/printenv LEX)
endef
define INNER_BODY
$(eval $(value DECL))$(info inner=[$(LEX)]/[$(shell /usr/bin/printenv LEX)])$(foreach MARK,one,$(info nested=[$(LEX)]/[$(shell /usr/bin/printenv LEX)]))
endef
$(foreach LEX,outer,$(foreach LEX,inner,$(INNER_BODY))$(foreach MARK,one,$(info outer=[$(LEX)]/[$(shell /usr/bin/printenv LEX)])))
.PHONY: owned
owned: ; @$(info cap=[$(CAP)] outside=[$(LEX)]/[$(shell /usr/bin/printenv LEX)]):
