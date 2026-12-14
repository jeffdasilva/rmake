KEY := TOKEN
private export TOKEN := global-private
define EDIT
dest: private unexport $(KEY) ?= $(file >>rhs-effects.txt,rhs target=[$@] value-origin=[$(origin TOKEN)])conditional
endef
MUTATE = $(info before target=[$@] value=[$(TOKEN)]/$(origin TOKEN))$(eval include edit.mk)$(info after target=[$@] value=[$(TOKEN)]/$(origin TOKEN))
define BEGIN_EAGER
owner: CAP := $(MUTATE)ready
endef
$(let TOKEN,,$(eval $(value BEGIN_EAGER)))
$(info reader value=[$(TOKEN)]/$(origin TOKEN))
.PHONY: all owner dest after
all: owner .WAIT dest .WAIT after
owner:
	@$(info owner value=[$(TOKEN)]/$(origin TOKEN) cap=[$(CAP)])printf 'owner env=[%s]\n' "$$TOKEN" > owner.txt

dest:
	@$(info dest value=[$(TOKEN)]/$(origin TOKEN))printf 'dest env=[%s]\n' "$$TOKEN" > dest.txt

after:
	@$(info after value=[$(TOKEN)]/$(origin TOKEN))printf 'after env=[%s]\n' "$$TOKEN" > after.txt
