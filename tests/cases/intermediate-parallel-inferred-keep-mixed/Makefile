all: x.end
%.end: broken .WAIT %.mid .WAIT named
	@echo end
%.mid: %.source
	@echo copied; cp $< $@
broken: ; @false
.SECONDARY: named
named: ; @echo named
