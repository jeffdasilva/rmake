export LEX := global
$(foreach LEX,loop,$(eval private unexport LEX += tail)$(info inside=[$(LEX)]/[$(shell /usr/bin/printenv LEX)])$(foreach N,n,$(info nested=[$(LEX)]/[$(shell /usr/bin/printenv LEX)])))
$(info outside=[$(LEX)]/[$(shell /usr/bin/printenv LEX)])
.PHONY: all
all: ; @:
