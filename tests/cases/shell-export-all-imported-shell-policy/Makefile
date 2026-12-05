export
SHELL := /bin/sh
$(info inherited=[$(shell /usr/bin/printenv SHELL)])
.PHONY: all explicit
all: explicit
	@$(info inherited-target=[$(shell /usr/bin/printenv SHELL)])/usr/bin/printenv SHELL
explicit: export SHELL := /bin//sh
explicit: ; @$(info explicit-target=[$(shell /usr/bin/printenv SHELL)])/usr/bin/printenv SHELL
