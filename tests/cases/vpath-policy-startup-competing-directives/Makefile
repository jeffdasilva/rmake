vpath %.part old
vpath %.part new
.PHONY: all configure report
all: configure report
configure:
	@printf 'configured\n'
report: item.part
	@printf 'selected=%s\n' '$<'
