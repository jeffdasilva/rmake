vpath %.part old
.PHONY: all configure report
all: configure report
configure:
	@$(eval vpath %.part new)printf 'configured\n'
report: item.part
	@printf 'selected=%s\n' '$<'
