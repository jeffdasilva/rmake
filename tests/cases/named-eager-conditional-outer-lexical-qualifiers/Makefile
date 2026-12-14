KEY := TOKEN

define SET
dest: private export TOKEN ?= $(file >>default.txt,first-[$@]-[$(origin TOKEN)])first
dest: private TOKEN ?= $(file >>default.txt,second-[$@]-[$(origin TOKEN)])second
dest: unexport TOKEN ?= $(file >>default.txt,third-[$@]-[$(origin TOKEN)])third
endef
define EAGER
owner: CAP := $(OBSERVE)ready
endef
OBSERVE = $(info before caller=[$(TOKEN)]/$(origin TOKEN))$(eval include edit.mk)$(info after caller=[$(TOKEN)]/$(origin TOKEN))
$(let TOKEN,outer,$(let TOKEN,near,$(eval $(value EAGER))))
$(info root=[$(TOKEN)]/$(origin TOKEN))
.PHONY: all owner dest after
all: owner .WAIT dest .WAIT after
owner dest after:
	@$(info $@=[$(TOKEN)]/$(origin TOKEN) cap=[$(CAP)])printf 'env=[%s]\n' "$$TOKEN" > $@.txt
