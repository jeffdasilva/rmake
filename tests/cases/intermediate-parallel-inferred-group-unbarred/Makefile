$(shell touch -d @1600000002 x.source; touch -d @1600000003 x.end x.peer)
all: x.end x.peer ; @echo done
%.end %.peer &: %.mid partner
	@cp $*.mid $*.end; cp $*.mid $*.peer

%.mid: %.source
	@printf 'started\n' >started; cp $< $@

partner:
	@for attempt in $$(seq 1 100); do \
	    test -e started && exit 0; \
	    sleep 0.01; \
	done; exit 3
