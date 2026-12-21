all: x.end ; @echo done
%.end %.peer &: %.mid .WAIT partner
	@cp $*.mid $*.end; cp $*.mid $*.peer

%.mid: %.source
	@printf 'started\n' >started; cp $< $@

partner:
	@for attempt in $$(seq 1 100); do \
	    test -e started && exit 0; \
	    sleep 0.01; \
	done; exit 3
