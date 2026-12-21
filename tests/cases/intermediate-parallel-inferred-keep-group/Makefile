all: x.end
%.end %.peer &: broken .WAIT %.mid
	@echo end
%.mid: %.source
	@echo copied; cp $< $@
broken: ; @false
