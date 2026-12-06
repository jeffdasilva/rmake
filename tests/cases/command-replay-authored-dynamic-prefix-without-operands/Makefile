PHASE := read
MAKEOVERRIDES = $(info alias phase=[$(PHASE)] mark=[$(MARK)] origin=[$(origin MARK)])MARK=from-public
override undefine MARK
SWITCH = $(info switch phase=[$(PHASE)])--silent
override MAKEFLAGS = $(SWITCH)
$(info read mark=[$(MARK)] origin=[$(origin MARK)])
PHASE := run
all:
	@$(info run mark=[$(MARK)] origin=[$(origin MARK)])printf 'env=[%s]\n' "$$MAKEFLAGS"
