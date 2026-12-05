export LEX := global
$(foreach LEX,loop,$(eval private unexport LEX +=)$(info inside=[$(LEX)]/[$(shell /usr/bin/printenv LEX)])$(foreach N,n,$(info nested=[$(LEX)]/[$(shell /usr/bin/printenv LEX)])))
$(info outside=[$(LEX)]/[$(shell /usr/bin/printenv LEX)])
.PHONY: all
all: ; @:
