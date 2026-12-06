PHASE := read
MAKEOVERRIDES = $(info alias phase=[$(PHASE)] mark=[$(MARK)] origin=[$(origin MARK)])MARK=from-public SIDE=$(origin MARK)
override undefine MARK
SWITCH = $(info switch phase=[$(PHASE)])--silent
override MAKEFLAGS = $(SWITCH) -- $(MAKEOVERRIDES)
$(info read mark=[$(MARK)] origin=[$(origin MARK)] side=[$(SIDE)])
PHASE := run
all:
	@$(info run mark=[$(MARK)] origin=[$(origin MARK)] side=[$(SIDE)])printf 'env=[%s]\n' "$$MAKEFLAGS"
