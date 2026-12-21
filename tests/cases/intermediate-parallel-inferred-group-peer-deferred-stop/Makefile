all: x.end
%.end %.peer &: %.mid .WAIT broken
	@echo unexpected-parent

%.mid: %.source
	@printf 'started\n' >started; \
	pid=$$(cat worker.pid); \
	for attempt in $$(seq 1 100); do \
	    kill -0 "$$pid" 2>/dev/null || break; \
	    sleep 0.01; \
	done; \
	rm -f worker.pid; cp $< $@

broken:
	@printf '%s\n' "$$$$" >worker.pid; \
	for attempt in $$(seq 1 100); do \
	    test -e started && break; \
	    sleep 0.01; \
	done; \
	test -e started || rm -f worker.pid; exit 1

x.peer: peer-late
.SECONDARY: peer-late
peer-late: ; @$(file >peer-started,unexpected):
