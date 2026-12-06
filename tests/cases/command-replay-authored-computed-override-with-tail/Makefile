OVERRIDE_NAME := MAKEOVERRIDES
PHASE := read
MAKEOVERRIDES = $(info public $(PHASE) mark=[$(MARK)]/$(origin MARK))MARK=from-public
override MAKEFLAGS = --no-print-directory -- $($(OVERRIDE_NAME)) TAIL=from-tail
$(info live mark=[$(MARK)]/$(origin MARK) tail=[$(TAIL)]/$(origin TAIL))
override undefine MARK
override undefine TAIL
PHASE := run
all: ; @$(info goal mark=[$(MARK)]/$(origin MARK) tail=[$(TAIL)]/$(origin TAIL)):
