.POSIX:
MAKEOVERRIDES = $(info public replay)MARK=from-public
override MAKEFLAGS = --no-print-directory -- ${-*-command-variables-*-} TAIL=from-tail
$(info live mark=[$(MARK)]/$(origin MARK) tail=[$(TAIL)]/$(origin TAIL))
override undefine MARK
override undefine TAIL
all: ; @$(info goal mark=[$(MARK)]/$(origin MARK) tail=[$(TAIL)]/$(origin TAIL)):
