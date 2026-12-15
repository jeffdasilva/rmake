include settings.mk
ifeq ($(MAKE_RESTARTS),)
.PHONY: force
settings.mk sibling.mk &: force
	+@$(eval MAKEFLAGS += -q)printf 'MODE := generated\n' > settings.mk
	@echo later > forbidden
endif
result:
	@printf 'loaded=[%s] stored=[%s] peer=[%s]\n' '$(MODE)' '$(file <settings.mk)' '$(file <sibling.mk)'
