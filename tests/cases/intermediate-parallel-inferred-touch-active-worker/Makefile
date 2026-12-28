all: x.end ; @echo done
%.end: %.mid partner
	@cp $< $@
%.mid: %.source
	@$(file >started,started)cp $< $@
partner:
	+@for attempt in $$(seq 1 100); do test -e x.mid && exit 0; sleep 0.01; done; exit 3
