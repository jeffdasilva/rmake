.DEFAULT_GOAL := all
$(shell touch -d @1600000000 watched.mk)

watched.mk: Makefile
	@printf '%s\n' "$$$$" > worker.pid; exit 1

# Wait for the earlier worker to exit before the later remake visit.
gate.mk:
	@$(shell while ! test -s worker.pid; do sleep 0.01; done; \
		read pid < worker.pid; \
		while read id name state rest 2>/dev/null < /proc/$$pid/stat; do \
			test "$$state" = Z && break; sleep 0.01; \
		done; rm worker.pid)sleep 0.12

all:
	@printf '%s\n' '$(VALUE)'
