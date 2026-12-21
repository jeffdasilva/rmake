vpath %.source search
$(shell touch -d @1600000001 search/x.mid; touch -d @1600000002 search/x.source)
all: x.end ; @echo done
%.end: %.mid partner
	@cp $< $@

%.mid: %.source
	@printf 'started\n' >started; cp $< $@

partner:
	@for attempt in $$(seq 1 100); do \
	    test -e started && exit 0; \
	    sleep 0.01; \
	done; exit 3
