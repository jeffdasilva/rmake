all: x.end
%.end: broken .WAIT %.mid
	@echo end
%.mid: %.source
	@echo copied; cp $< $@
broken: ; +@false
