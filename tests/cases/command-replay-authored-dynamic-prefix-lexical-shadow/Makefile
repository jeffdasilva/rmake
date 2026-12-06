PHASE := read
MAKEOVERRIDES = $(info alias phase=[$(PHASE)] mark=[$(MARK)] origin=[$(origin MARK)])MARK=from-public SIDE=$(origin MARK)
override undefine MARK
SWITCH = $(info switch phase=[$(PHASE)])--silent
$(let MAKEFLAGS,--silent -- SHADOW=from-lexical,$(eval override MAKEFLAGS = $$(SWITCH) -- $$(MAKEOVERRIDES))$(info lexical shadow=[$(SHADOW)] shadow-origin=[$(origin SHADOW)] mark=[$(MARK)] origin=[$(origin MARK)]))
$(info read shadow=[$(SHADOW)] shadow-origin=[$(origin SHADOW)] mark=[$(MARK)] origin=[$(origin MARK)] side=[$(SIDE)])
PHASE := run
all:
	@$(info run mark=[$(MARK)] origin=[$(origin MARK)] side=[$(SIDE)])printf 'env=[%s]\n' "$$MAKEFLAGS"
