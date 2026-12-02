vpath %.part old
.PHONY: all configure report
all: configure report
configure:
	@$(eval vpath %.part new)$(eval vpath %.part newest)printf 'configured\n'
report: item.part
	@printf 'selected=%s\n' '$<'
